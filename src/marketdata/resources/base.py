import csv
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from httpx import Response

from marketdata.exceptions import ParseError
from marketdata.input_types.base import (
    BaseInputType,
    OutputFormat,
    UserUniversalAPIParams,
)
from marketdata.internal_settings import GLOBAL_EXCLUDED_PARAMS
from marketdata.output_handlers import get_dataframe_output_handler
from marketdata.output_types.columns import _column_names, _model_columns
from marketdata.settings import settings
from marketdata.utils import (
    _check_column_lengths,
    _csv_records,
    _reads_as_json_or_html,
    _unreadable_csv,
    column_key,
    csv_header,
    parse_error,
    parse_json,
    validate_single_param,
)

if TYPE_CHECKING:
    from marketdata.client import MarketDataClient

NO_DATA_BODY = {"s": "no_data"}


def model_columns(output_model: type, requested: list[str] | None = None) -> list[str]:
    """List the columns a result of an output model carries.

    Args:
        output_model: An output model.
        requested: The ``columns=`` filter. A name matches a column case- and
            space-insensitively by its column name, its field name or, on a
            human-readable model, the API name at the same position of its
            ``api_model`` twin. The API's own aliases (``open`` for ``o``) are
            not matched.

    Returns:
        Every column name, as the API spells it, in field order or, under a
        filter, the matched ones in request order without duplicates. The full
        list when no name matches, and an empty one for a class that is not a
        dataclass.

    Raises:
        ValueError: If a human-readable model and its ``api_model`` twin have
            different column counts.
    """
    return _model_columns(output_model, requested)


def _parse_json_object(
    response: Response, output_model: type, *, exact: bool = False
) -> dict[str, Any]:
    """Decode a response body that must be a JSON object carrying at least one
    of the output model's columns, with every column one length.

    Args:
        response: The answer to decode.
        output_model: The output model of the resource.
        exact: Decode each number with a fraction as a ``Decimal``, as
            ``parse_json`` does.

    Returns:
        The decoded object.

    Raises:
        ParseError: If the body is not valid JSON, holds a number that is not
            finite, is not a JSON object, carries none of the model's columns,
            or holds lists of different lengths under two of its keys but the
            status flag ``s``.
    """
    data = parse_json(response, exact=exact)
    if not isinstance(data, dict):
        raise parse_error(response, "not a JSON object")
    if not any(column in data for column in model_columns(output_model)):
        raise parse_error(response, "none of this resource's fields")
    _check_column_lengths(response, data)
    return data


def _parse_json_columns(response: Response, *, exact: bool = False) -> Any:
    """Decode a column-oriented answer whose columns must all be one length.

    Args:
        response: The answer to decode.
        exact: Decode each number with a fraction as a ``Decimal``, as
            ``parse_json`` does.

    Returns:
        The decoded body.

    Raises:
        ParseError: If the body is not valid JSON, holds a number that is not
            finite, or holds lists of different lengths under two of its keys
            but the status flag ``s``.
    """
    data = parse_json(response, exact=exact)
    _check_column_lengths(response, data)
    return data


def _check_csv_header(
    response: Response, output_model: type, *, with_header: bool
) -> None:
    """Refuse a CSV answer whose header names none of the resource's columns.

    Args:
        response: The CSV answer.
        output_model: The output model of the resource.
        with_header: Whether the answer starts with a header row.

    Raises:
        ParseError: If the answer starts with a header row that names none of
            the model's columns, or with one the ``csv`` module cannot read,
            or, without a header row, if it is labeled or shaped as JSON or
            HTML.
    """
    if not with_header:
        if _reads_as_json_or_html(response):
            raise parse_error(response, "JSON or HTML, not CSV")
        return
    try:
        incoming = next(_csv_records(response.text), None)
    except csv.Error as exc:
        raise _unreadable_csv(response, exc) from exc
    known = {column_key(name) for name in model_columns(output_model)}
    if incoming is not None and not any(column_key(name) in known for name in incoming):
        raise parse_error(response, f"unknown columns {incoming!r}")


@contextmanager
def model_errors(response: Response) -> Iterator[None]:
    """Turn a model refusing a value into a ``ParseError``.

    A model raises ``TypeError`` or ``ValueError`` for a value it cannot
    hold: a price that is not a number, a date it cannot read. Those are the
    right answers for a model a caller builds by hand, and the wrong ones
    here, where the value came off the wire: a caller who wrote
    ``except BaseMarketdataException`` does not catch a built-in, so the
    output format decided whether a call raised, which #91 forbids (#50
    review).
    """
    try:
        yield
    except (TypeError, ValueError) as exc:
        raise parse_error(response, str(exc)) from exc


@contextmanager
def merged_model_errors(
    responses: list[Response], build_alone: Callable[[Response], object]
) -> Iterator[None]:
    """``model_errors`` for a result merged from the answers of several
    requests: the chunks of ``stocks.candles``, the symbols of
    ``options.quotes``.

    The ``ParseError`` names the answer a refused value came from, with that
    answer's own refusal: its URL, status, request id and body excerpt are
    what support reads, and the last answer of a merge is usually a healthy
    one (#50 review). Finding it costs nothing while the call works: only
    after a refusal is each answer built again on its own, in request order,
    and the first one refused is named with the reason it was refused for.
    That is not always the reason the merge was refused for, since two
    answers can each carry a bad value in a different field. A refusal no
    answer produces alone could only come from the merge, which no model does
    today; the last answer is named then, with the merge's reason.
    """
    try:
        yield
    except (TypeError, ValueError) as exc:
        response, reason = _first_refusal(responses, build_alone) or (
            responses[-1],
            exc,
        )
        raise parse_error(response, str(reason)) from reason


def _first_refusal(
    responses: list[Response], build_alone: Callable[[Response], object]
) -> tuple[Response, Exception] | None:
    for response in responses:
        try:
            build_alone(response)
        except Exception as refusal:  # any failure to build it alone locates it
            return response, refusal
    return None


def no_data_result(
    user_universal_params: UserUniversalAPIParams,
    output_model: type,
    *,
    as_records: bool,
    index_columns: list[str] | None = None,
    response: Response | None = None,
    omit_fields: Collection[str] = (),
):
    """Build the empty result of an answer with no data in the output format.

    Args:
        user_universal_params: The call's parameters: the output format, the
            ``columns=`` filter and the CSV options.
        output_model: The model of the resource.
        as_records: Whether the INTERNAL result is a list of models.
        index_columns: The columns a DataFrame is indexed by, when present.
        response: The answer, whose body the JSON result echoes when it has one.
        omit_fields: Fields of the model the answer would not carry, because
            the API sends them only on request and the call did not ask.

    Returns:
        A DataFrame with the model's columns and no rows, ``[]`` or ``None``
        on INTERNAL, the API's ``{"s": "no_data"}`` body as JSON, or the path
        of a header-only CSV. The DataFrame and the CSV header carry only the
        requested columns under a ``columns=`` filter, as a populated answer
        does.
    """
    output_format = user_universal_params.output_format
    omitted = {_column_names(output_model)[name] for name in omit_fields}
    columns = [
        column
        for column in model_columns(output_model, user_universal_params.columns)
        if column not in omitted
    ]

    if output_format == OutputFormat.DATAFRAME:
        empty = {column: [] for column in columns}
        handler = get_dataframe_output_handler()
        return handler(empty, output_model, user_universal_params).get_result(
            index_columns=index_columns or []
        )

    if output_format == OutputFormat.INTERNAL:
        return [] if as_records else None

    if output_format == OutputFormat.JSON:
        # A body that does not decode is still the empty answer: the output
        # format must not decide whether a call raises.
        if response is None:
            return dict(NO_DATA_BODY)
        try:
            body = parse_json(response)
        except ParseError:
            return dict(NO_DATA_BODY)
        # The CSV placeholder `""` decodes too: only an object is the API's body.
        return body if isinstance(body, dict) else dict(NO_DATA_BODY)

    if output_format == OutputFormat.CSV:
        # The caller who asked for no header gets an empty file, not a header.
        if user_universal_params.add_headers is False:
            return user_universal_params.write_file("")
        return user_universal_params.write_file(csv_header(columns))

    # Unreachable: the output format was validated by the Pydantic model.
    raise ValueError(f"Invalid output format: {output_format}")  # pragma: no cover


class BaseResource:
    def __init__(self, client: "MarketDataClient"):
        self.client = client
        self.logger = self.client.logger
        self.logger.debug(
            f"Initializing {self.__class__.__name__} API handler resource"
        )

    def _build_url(
        self,
        path: str,
        user_universal_params: UserUniversalAPIParams,
        input_params: BaseInputType,
        extra_params: dict[str, Any] | None = None,
        excluded_params: list[str] | None = None,
    ) -> str:
        url = path
        extra_params = extra_params or {}
        excluded_params = excluded_params or []

        user_universal_params_data = user_universal_params.model_dump(
            exclude_none=True, exclude_unset=True, by_alias=True
        )
        user_universal_params_data = {
            k: v
            for k, v in user_universal_params_data.items()
            if k not in excluded_params
        }
        input_params_data = input_params.model_dump(
            exclude_none=True, exclude_unset=True, by_alias=True
        )

        excluded_extra_params = [
            field for field in UserUniversalAPIParams.model_fields.keys()
        ]
        excluded_extra_params.extend(
            [field for field in input_params.__class__.model_fields.keys()]
        )

        input_params_data = {
            k: v for k, v in input_params_data.items() if k not in excluded_params
        }
        extra_params_data = {
            k: v
            for k, v in extra_params.items()
            if k not in excluded_params and k not in excluded_extra_params
        }
        params_data = {
            "format": user_universal_params.api_format,
        }
        params_data.update(user_universal_params_data)
        params_data.update(input_params_data)
        params_data.update(extra_params_data)

        params_data = {
            k: validate_single_param(k, v)
            for k, v in params_data.items()
            if k not in GLOBAL_EXCLUDED_PARAMS
        }

        params_string = urlencode(params_data)
        if params_string:
            url += f"?{params_string}"
        return url

    def _get_settings_params(self) -> UserUniversalAPIParams:
        settings_params_dict = {
            "output_format": settings.marketdata_output_format,
            "date_format": settings.marketdata_date_format,
            "columns": settings.marketdata_columns,
            "add_headers": settings.marketdata_add_headers,
            "use_human_readable": settings.marketdata_use_human_readable,
            "mode": settings.marketdata_mode,
        }
        settings_params_dict = {
            k: v for k, v in settings_params_dict.items() if v is not None
        }
        return UserUniversalAPIParams(**settings_params_dict)

    def _validate_user_universal_params(
        self,
        default_params: UserUniversalAPIParams,
        user_universal_params: UserUniversalAPIParams,
    ) -> UserUniversalAPIParams:
        settings_params_data = self._get_settings_params().model_dump(
            exclude_unset=True, exclude_none=True
        )
        default_params_data = default_params.model_dump(
            exclude_unset=True, exclude_none=True
        )
        user_universal_params_data = user_universal_params.model_dump(
            exclude_unset=True, exclude_none=True
        )

        result_data = settings_params_data
        result_data.update(default_params_data)
        result_data.update(user_universal_params_data)

        # Only default the filename when nobody supplied one. The validator mints a
        # timestamped path in output/ for None, so forcing None here unconditionally
        # threw away a caller-supplied (and already validated) filename (#60).
        result_data.setdefault("filename", None)
        user_universal_params = UserUniversalAPIParams.model_validate(result_data)

        # A column-filtered answer can omit `s`, which the INTERNAL models require.
        if user_universal_params.output_format == OutputFormat.INTERNAL:
            user_universal_params.columns = None

        return user_universal_params
