import threading
import time
from importlib.metadata import version
from logging import DEBUG, INFO, Logger

from httpx import Client, DecodingError, RequestError, Response

from marketdata.api_error import get_resource_retry_adapter
from marketdata.exceptions import (
    NOT_AVAILABLE,
    AuthenticationError,
    BadRequestError,
    ForbiddenError,
    InternalError,
    MarketdataHttpError,
    NetworkError,
    NotFoundError,
    ParseError,
    RateLimitError,
    ServerError,
)
from marketdata.input_types.base import UserUniversalAPIParams
from marketdata.internal_settings import (
    HEADER_REQUEST_ID,
    MAX_CONCURRENT_REQUESTS,
    MAX_CREDIT_WINDOW_SECONDS,
    MAX_RETRY_ATTEMPTS,
    NO_TOKEN_VALUE,
    REQUEST_TIMEOUT,
    read_header,
)
from marketdata.logger import get_logger
from marketdata.meta import ResponseMeta, record_meta
from marketdata.rate_limit_tracker import RateLimitTracker
from marketdata.resources.funds import FundsResource
from marketdata.resources.markets import MarketsResource
from marketdata.resources.options import OptionsResource
from marketdata.resources.stocks import StocksResource
from marketdata.resources.utilities import UtilitiesResource
from marketdata.retry import parse_retry_after
from marketdata.settings import settings
from marketdata.types import UserRateLimits
from marketdata.utils import (
    format_duration_log,
    obfuscate_token,
    parse_csv_errmsg,
    resume_long_text,
)


class MarketDataClient:
    def __init__(
        self,
        token: str = None,
        logger: Logger = None,
        max_retries: int = MAX_RETRY_ATTEMPTS,
    ):
        """Build the client and, when it has a token, seed the credit tracker.

        Args:
            token: The API token. Falls back to the ``MARKETDATA_TOKEN``
                setting; with neither, the client starts in demo mode.
            logger: The logger to write to. The SDK's own when omitted.
            max_retries: Retries after the first attempt of each request.

        Raises:
            ValueError: ``max_retries`` is negative.
            BaseMarketdataException: The start-up ``/user/`` request failed.
        """
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        self.token = token or settings.marketdata_token
        self.max_retries = max_retries
        self.library_version = version("marketdata-sdk-py")
        self.library_user_agent = self._get_user_agent()

        self.logger = logger or get_logger()
        self.logger.info("Initializing MarketDataClient")
        logged_token = (
            self.token if self.token == NO_TOKEN_VALUE else obfuscate_token(self.token)
        )
        self.logger.debug(f"Token: {logged_token}")
        self.logger.debug(f"Base URL: {settings.marketdata_base_url}")
        self.logger.debug(f"API Version: {settings.marketdata_api_version}")

        self.base_url = settings.marketdata_base_url
        self.api_version = settings.marketdata_api_version
        self.headers = self._get_headers()
        self.client = self._get_client()
        self.default_params = UserUniversalAPIParams()

        # One budget for every request of this client, whichever endpoint or
        # fan-out sends it. It exists before `_setup_rate_limits`, whose
        # `/user/` request already takes a slot.
        self._request_slots = threading.BoundedSemaphore(MAX_CONCURRENT_REQUESTS)

        # The private credit tracker behind the pre-flight check; the
        # request-scoped numbers travel with each result (marketdata.get_meta).
        self._rate_limits = RateLimitTracker()
        self._setup_rate_limits()

        # Set resources
        self.funds = FundsResource(client=self)
        self.markets = MarketsResource(client=self)
        self.options = OptionsResource(client=self)
        self.stocks = StocksResource(client=self)
        self.utilities = UtilitiesResource(client=self)

    def __del__(self):
        if hasattr(self, "client"):
            self.client.close()

    def _get_user_agent(self) -> str:
        return f"marketdata-sdk-py/{self.library_version}"

    def _get_headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "User-Agent": self.library_user_agent,
        }
        if self.token is NO_TOKEN_VALUE:
            headers.pop("Authorization")
            self.logger.warning("No token provided, starting in demo mode")
        return headers

    def _get_client(self) -> Client:
        return Client(
            base_url=settings.marketdata_base_url,
            headers=self.headers,
            # On the client, not on each call: httpx defaults to 5 seconds, so
            # anything that reached this object without going through
            # `_make_request` used a bound nobody chose (#64).
            timeout=REQUEST_TIMEOUT,
        )

    def _check_rate_limits(self, raise_error: bool = True):
        """Pre-flight check (SDK requirements §8.3) against the private tracker.

        One state refuses a request: the account is known to have no credits
        left, in a window that has not reset yet. The other two used to raise
        here and could not recover, because the tracker is fed by answers and
        this runs before the request (#42):

        - **Unknown credits.** The tracker starts empty, and answers without
          credit headers leave it empty. Refusing here meant the state could
          never be learned, and the client stayed bricked until it was built
          again. The request goes out and its answer fills the tracker.
        - **Exhausted credits in a window that already reset.** The state
          describes a window that is over, so it is dropped rather than
          consulted, and the next answer replaces it. Reading the balance
          from ``/user/`` instead would spend a request to learn what the
          next answer says anyway.

        A reset time further in the past than a credit window can be is not a
        window that closed, it is a value this client could not read (a header
        that is not an epoch, a hand-built state, a clock that disagrees with
        the API by more than a day). The request goes out, because refusing on
        a number the SDK does not understand is the failure this fixes, but the
        state is kept: it may be a real "no credits left" whose reset time is
        the only unreadable part, and the next answer replaces it anyway.
        """
        if not raise_error:
            return
        state = self._rate_limits.state
        if state is None or state.credits_remaining > 0:
            return

        reset_at = state.reset_time.isoformat()
        seconds_to_reset = state.reset_timestamp - time.time()
        if seconds_to_reset < -MAX_CREDIT_WINDOW_SECONDS:
            self.logger.warning(
                "Ignoring a credit state whose reset time is not a time this "
                f"client can read: {reset_at}"
            )
            return
        if seconds_to_reset <= 0:
            self._rate_limits.discard(state)
            return

        # No log here: `api_error_handler` writes the one ERROR line every
        # terminal failure gets (SDK requirements §7), and this refusal passes
        # through it like any other. Logging again made alerting that counts
        # ERROR records read one refusal as two.
        raise RateLimitError(
            f"No API credits left until the limit resets at {reset_at}: "
            "the request was not sent",
            retry_after=seconds_to_reset,
        )

    @staticmethod
    def _error_message(response: Response) -> tuple[str, bool]:
        """The API's ``errmsg`` when the body carries one, else the raw body.

        The message is read from the JSON envelope and, failing that, from the
        CSV one (``s,errmsg`` and one row), because the output format the
        caller asked for must not change which exception a request raises or
        what it says (#91).

        Bounded so a malformed or hostile response cannot balloon exception
        messages and log output. The flag says whether an ``errmsg`` was found,
        which is what separates "invalid question" from "empty answer" on 404.

        An ``errmsg`` that is not a string (``null``, a list, an object) still
        counts as one, since the API said something and a 404 carrying it is
        not the empty answer. The message shown is then the raw body rather
        than Python's ``repr`` of the decoded value, which told the reader
        nothing.
        """
        try:
            errmsg = response.json()["errmsg"]
        except Exception:
            errmsg = parse_csv_errmsg(response.text)
            if errmsg is None:
                return resume_long_text(response.text, max_length=500), False
        if not isinstance(errmsg, str):
            errmsg = response.text
        return resume_long_text(errmsg, max_length=500), True

    def _raise_for_status(self, response: Response) -> None:
        """Map the HTTP status to the exception taxonomy (SDK requirements §9.1).

        Returns normally for success and for a 404 without ``errmsg``: that is
        the API's "no data" answer to a valid question, and the resource
        renders an empty result for it.
        """
        status = response.status_code
        if status < 400:
            return

        message, has_errmsg = self._error_message(response)
        context = dict(request=response.request, response=response)

        if status == 400:
            raise BadRequestError(message, **context)
        if status == 401:
            raise AuthenticationError(message, **context)
        if status == 403:
            raise ForbiddenError(message, **context)
        if status == 404:
            if has_errmsg:
                raise NotFoundError(message, **context)
            return
        if status == 429:
            raise RateLimitError(
                message,
                response=response,
                retry_after=parse_retry_after(response.headers.get("Retry-After")),
            )
        if status == 500:
            raise InternalError(message, **context)
        if status > 500:
            raise ServerError(message, **context)
        raise MarketdataHttpError(message, **context)

    def _setup_rate_limits(self):
        if self.token is NO_TOKEN_VALUE:
            return
        self.logger.debug("Setting up rate limits")
        # Retried like any other request. It is the one call no resource makes,
        # so without this a single connect timeout at start-up, now bounded at
        # 2 seconds (#64), fails the constructor outright. The status check is
        # off: `/user/` has no entry in the `/status/` service list, and asking
        # for one while building the client would be a second request.
        retry_adapter = get_resource_retry_adapter(self, "/user/", check_status=False)
        retry_adapter(
            self._make_request,
            method="GET",
            url="user/",
            check_rate_limits=False,
            include_api_version=False,
            response_log_level=DEBUG,
            authoritative_credits=True,
        )

    def _extract_rate_limits(self, response: Response) -> UserRateLimits | None:
        self.logger.debug("Extracting response rate limits from response headers")
        try:
            return UserRateLimits(
                credit_limit=int(response.headers["x-api-ratelimit-limit"]),
                credits_remaining=int(response.headers["x-api-ratelimit-remaining"]),
                reset_time=int(response.headers["x-api-ratelimit-reset"]),
                credits_consumed=int(response.headers["x-api-ratelimit-consumed"]),
            )
        except KeyError:
            # No credit headers (the /status/ and /headers/ utilities, some
            # error answers): nothing to track.
            self.logger.debug("Response carries no rate-limit headers")
            return None
        except ValueError as e:
            # Malformed headers must not crash the request that already
            # succeeded.
            self.logger.warning(
                f"Could not extract rate limits from response headers: {e!r}"
            )
            return None

    def _pre_request_logs(self, method: str, url: str, **kwargs):
        self.logger.debug(f"Making request to URL: {self.base_url}/{url}")

    def _post_request_logs(self, response: Response, response_log_level: int = INFO):
        cf_request_id = read_header(response, HEADER_REQUEST_ID) or NOT_AVAILABLE
        duration = format_duration_log(response.elapsed.total_seconds() * 1000)
        method = response.request.method
        status = response.status_code
        url = response.request.url
        message = f"{method} {status} {duration} {cf_request_id} {url}"
        self.logger.log(response_log_level, message)

    def _make_request(
        self,
        method: str,
        url: str,
        check_rate_limits: bool = True,
        part_of_result: bool = True,
        include_api_version: bool = True,
        authoritative_credits: bool = False,
        response_log_level: int = INFO,
        **kwargs,
    ) -> Response:
        """Send one HTTP request and map its outcome to the SDK's exceptions.

        The request holds one of the client's request slots only for the HTTP
        exchange itself: it waits for a free slot after the pre-flight check,
        and a retry sleeping through its backoff holds none.

        Args:
            method: The HTTP method.
            url: The path, relative to the base URL.
            check_rate_limits: Refuse the request when the account is known to
                have no credits left.
            part_of_result: Record the response's metadata in the caller's
                scope.
            include_api_version: Prefix the path with the API version.
            authoritative_credits: Let this response replace the tracked credit
                state instead of being weighed against it.
            response_log_level: The level of the line logged for the response.
            **kwargs: Passed to ``httpx.Client.request``.

        Returns:
            The response, including a 404 without ``errmsg`` and a 204, which
            are the API's "no data" answers.

        Raises:
            RateLimitError: The pre-flight check refused the request, or the
                API answered 429.
            NetworkError: There was no usable answer (a connection failure, a
                timeout, a protocol or proxy error).
            ParseError: The body does not match its ``Content-Encoding``.
            MarketdataHttpError: The API answered with an error status; the
                subclass names it.
        """
        if self.token is NO_TOKEN_VALUE:
            check_rate_limits = False

        self._check_rate_limits(raise_error=check_rate_limits)

        if include_api_version:
            url = f"{self.api_version}/{url}"

        self._pre_request_logs(method, url, **kwargs)
        try:
            # No `timeout=` here: the client carries the fixed one (§10),
            # so there is one place to read it and no argument a resource
            # could use to give itself a longer bound.
            with self._request_slots:
                response = self.client.request(method, url, **kwargs)
        except DecodingError as exc:
            # The API answered but the body does not match its Content-Encoding
            # (an intercepting proxy): the answer is unusable, not missing.
            raise ParseError(
                f"{type(exc).__name__}: {exc}", request=exc.request
            ) from exc
        except RequestError as exc:
            # No usable answer (connection failure, timeout, protocol or proxy
            # error). httpx attaches the request on every send; the retry loop
            # decides from the cause whether another attempt can help.
            raise NetworkError(
                f"{type(exc).__name__}: {exc}", request=exc.request
            ) from exc
        self._post_request_logs(response, response_log_level)

        # Every response that carries credit headers, error answers included,
        # feeds the pre-flight tracker, which ignores an envelope that is not
        # this account's. The request-scoped copy reports what the answer said
        # whatever that is, and goes to the caller's result through the scope
        # the resource decorator opened, unless the response is bookkeeping
        # (the status cache refresh).
        rate_limits = self._extract_rate_limits(response)
        if rate_limits is not None:
            self._rate_limits.update(rate_limits, authoritative=authoritative_credits)
            self.logger.debug(
                f"Credits: {rate_limits.credits_consumed} consumed, "
                f"{rate_limits.credits_remaining}/{rate_limits.credit_limit} "
                f"remaining, reset at {rate_limits.reset_time.isoformat()}"
            )
        if part_of_result:
            record_meta(ResponseMeta.from_response(response, rate_limits))

        self._raise_for_status(response)

        return response
