"""Request-scoped response metadata (#49, SDK requirements §8.2): every
result carries the credits its own request cost, also under concurrency."""

import copy
import dataclasses
import gc
import pathlib
import pickle
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from unittest.mock import patch

import httpx
import pytest

import marketdata
from marketdata.api_status import API_STATUS_DATA
from marketdata.input_types.base import OutputFormat
from marketdata.meta import (
    CsvPath,
    ResponseMeta,
    ResultDict,
    ResultList,
    attach_meta,
    get_meta,
)
from marketdata.types import UserRateLimits

PRICES_URL = "https://api.marketdata.app/v1/stocks/prices/"
EXPIRATIONS_URL = "https://api.marketdata.app/v1/options/expirations/AAPL/"
CANDLES_URL = "https://api.marketdata.app/v1/stocks/candles/H/AAPL/"
QUOTES_URL = "https://api.marketdata.app/v1/options/quotes/"
STATUS_URL = "https://api.marketdata.app/status/"
RESET = 1734567890
NO_DATA = {"s": "no_data"}


def prices_body(symbol="AAPL"):
    return {
        "s": "ok",
        "symbol": [symbol],
        "mid": [190.5],
        "change": [1.5],
        "changepct": [0.008],
        "updated": [RESET],
    }


def credit_headers(consumed, remaining, limit=100, reset=RESET, request_id="abc-EZE"):
    return {
        "x-api-ratelimit-limit": str(limit),
        "x-api-ratelimit-remaining": str(remaining),
        "x-api-ratelimit-reset": str(reset),
        "x-api-ratelimit-consumed": str(consumed),
        "cf-ray": request_id,
    }


@pytest.fixture
def real_headers(client):
    """The conftest client patches header extraction at the instance level and
    seeds the tracker from its own headers; these tests read real headers and
    start from a known balance in the same reset window."""
    client.__dict__.pop("_extract_rate_limits", None)
    client._rate_limits.reset(
        UserRateLimits(
            credit_limit=100,
            credits_remaining=100,
            reset_time=RESET,
            credits_consumed=0,
        )
    )
    return client


def test_every_output_format_carries_the_response_meta(
    respx_mock, real_headers, tmp_path
):
    client = real_headers
    respx_mock.get(PRICES_URL).respond(
        json=prices_body(), status_code=200, headers=credit_headers(3, 97)
    )

    records = client.stocks.prices("AAPL", output_format=OutputFormat.INTERNAL)
    body = client.stocks.prices("AAPL", output_format=OutputFormat.JSON)
    path = client.stocks.prices(
        "AAPL", output_format=OutputFormat.CSV, filename=str(tmp_path / "p.csv")
    )

    # The containers still are what callers expect them to be.
    assert isinstance(records, list) and type(records) is ResultList
    assert isinstance(body, dict) and type(body) is ResultDict
    assert isinstance(path, str) and type(path) is CsvPath
    assert pathlib.Path(path).exists()
    expected = ResponseMeta(
        status_code=200,
        request_id="abc-EZE",
        rate_limits=UserRateLimits(
            credit_limit=100, credits_remaining=97, reset_time=RESET, credits_consumed=3
        ),
    )
    for result in (records, body, path):
        assert get_meta(result) == expected
        assert result.meta == expected


@pytest.mark.parametrize("handler", ["pandas", "polars"])
def test_dataframes_carry_the_response_meta(respx_mock, real_headers, handler):
    with patch("marketdata.output_handlers.DATAFRAME_HANDLERS_PRIORITY", [handler]):
        respx_mock.get(PRICES_URL).respond(
            json=prices_body(), status_code=200, headers=credit_headers(2, 98)
        )

        df = real_headers.stocks.prices("AAPL", output_format=OutputFormat.DATAFRAME)

    assert get_meta(df).rate_limits.credits_consumed == 2
    assert len(df) == 1


def test_single_object_results_carry_the_response_meta(respx_mock, real_headers):
    respx_mock.get(EXPIRATIONS_URL).respond(
        json={"s": "ok", "expirations": ["2025-01-17"], "updated": RESET},
        status_code=200,
        headers=credit_headers(1, 99, request_id="single-1"),
    )

    expirations = real_headers.options.expirations(
        "AAPL", output_format=OutputFormat.INTERNAL
    )

    assert len(expirations.expirations) == 1
    assert get_meta(expirations).request_id == "single-1"


def test_no_data_results_carry_the_meta_when_they_can(respx_mock, real_headers):
    respx_mock.get(PRICES_URL).respond(
        json=NO_DATA, status_code=404, headers=credit_headers(0, 100)
    )
    respx_mock.get(EXPIRATIONS_URL).respond(
        json=NO_DATA, status_code=404, headers=credit_headers(0, 100)
    )

    empty = real_headers.stocks.prices("AAPL", output_format=OutputFormat.INTERNAL)
    nothing = real_headers.options.expirations(
        "AAPL", output_format=OutputFormat.INTERNAL
    )

    assert empty == []
    assert get_meta(empty).status_code == 404
    assert get_meta(empty).rate_limits.credits_consumed == 0
    # None cannot carry anything: documented limitation.
    assert nothing is None
    assert get_meta(nothing) is None


def test_a_failed_call_reports_the_credits_it_was_billed(respx_mock, real_headers):
    """A failure is billed like any other answer, so the exception carries the
    same metadata a result would: `get_meta(exc)` says what the call cost."""
    respx_mock.get(PRICES_URL).respond(
        json={"s": "error", "errmsg": "Symbol not found."},
        status_code=404,
        headers=credit_headers(10, 90, request_id="failed-1"),
    )

    with pytest.raises(marketdata.NotFoundError) as exc_info:
        real_headers.stocks.prices("ZZZZ", output_format=OutputFormat.INTERNAL)

    meta = get_meta(exc_info.value)
    assert meta is not None
    assert meta.status_code == 404
    assert meta.request_id == "failed-1"
    assert meta.rate_limits.credits_consumed == 10
    assert meta.rate_limits.credits_remaining == 90


def test_a_failure_with_no_response_carries_no_meta(client):
    """A call that never reached the API (the pre-flight check) has nothing to
    report, and nothing is invented for it."""
    client._rate_limits.reset(
        UserRateLimits(
            credit_limit=100,
            credits_remaining=0,
            # A window that has not reset yet, which is the only state the
            # pre-flight check refuses (#42).
            reset_time=time.time() + 3600,
            credits_consumed=0,
        )
    )

    with pytest.raises(marketdata.RateLimitError) as exc_info:
        client.stocks.prices("AAPL", output_format=OutputFormat.INTERNAL)

    assert get_meta(exc_info.value) is None


def test_concurrent_calls_keep_their_own_consumed_credits(respx_mock, real_headers):
    """The issue's test: parallel calls with distinct consumed values, each
    result carries its own, and no shared state is read for attribution."""
    client = real_headers
    costs = {f"SYM{i}": i + 1 for i in range(8)}
    client._rate_limits.reset(
        UserRateLimits(
            credit_limit=1000,
            credits_remaining=1000,
            reset_time=RESET,
            credits_consumed=0,
        )
    )

    def answer(request):
        symbol = request.url.params["symbols"]
        return httpx.Response(
            200,
            json=prices_body(symbol),
            headers=credit_headers(costs[symbol], 1000 - costs[symbol], limit=1000),
        )

    respx_mock.get(PRICES_URL).mock(side_effect=answer)

    with ThreadPoolExecutor(max_workers=len(costs)) as pool:
        results = dict(
            zip(
                costs,
                pool.map(
                    lambda s: client.stocks.prices(
                        s, output_format=OutputFormat.INTERNAL
                    ),
                    costs,
                ),
            )
        )

    for symbol, cost in costs.items():
        meta = get_meta(results[symbol])
        assert meta.rate_limits.credits_consumed == cost
        assert meta.rate_limits.credits_remaining == 1000 - cost
        assert results[symbol][0].symbol == symbol
    # The private tracker ends at the lowest balance whatever the completion
    # order, which is all the pre-flight check needs.
    assert client._rate_limits.state.credits_remaining == 1000 - max(costs.values())


def test_fan_out_meta_adds_up_the_chunks(load_json, respx_mock, real_headers):
    chunk = load_json("stocks_candles_response_200")
    respx_mock.get(CANDLES_URL).mock(
        side_effect=[
            httpx.Response(
                200, json=chunk, headers=credit_headers(5, 95, request_id="chunk-1")
            ),
            httpx.Response(
                200, json=chunk, headers=credit_headers(7, 88, request_id="chunk-2")
            ),
        ]
    )

    candles = real_headers.stocks.candles(
        "AAPL",
        resolution="H",
        from_date="2023-01-01",
        to_date="2024-06-01",
        output_format=OutputFormat.INTERNAL,
    )

    meta = get_meta(candles)
    assert meta.responses == 2
    assert meta.rate_limits.credits_consumed == 12
    assert meta.rate_limits.credits_remaining == 88
    assert meta.request_id in {"chunk-1", "chunk-2"}
    assert len(candles) == 2 * len(chunk["t"])


@pytest.mark.parametrize("empty_first", [False, True])
def test_a_dropped_no_data_symbol_does_not_label_the_call(
    load_json, respx_mock, real_headers, empty_first
):
    """A symbol answering 404 `no_data` is recorded (it is billed) and then
    dropped from the merge. It must not lend the call its status nor its
    request id: `request_id` is what a caller quotes in a support ticket, so
    it has to name a request that produced part of this result. Asserted in
    both orders, since which response lands last is up to the thread pool."""
    quotes = load_json("options_quotes_response_200")
    url = "https://api.marketdata.app/v1/options/quotes/"
    respx_mock.get(url + "HASDATA/").respond(
        json=quotes,
        status_code=200,
        headers=credit_headers(1, 98, request_id="has-data"),
    )
    respx_mock.get(url + "NODATA/").respond(
        json=NO_DATA,
        status_code=404,
        headers=credit_headers(0, 99, request_id="no-data"),
    )
    symbols = ["NODATA", "HASDATA"] if empty_first else ["HASDATA", "NODATA"]

    result = real_headers.options.quotes(symbols, output_format=OutputFormat.INTERNAL)

    meta = get_meta(result)
    assert len(result.optionSymbol) == len(quotes["optionSymbol"])
    assert meta.status_code == 200
    assert meta.request_id == "has-data"
    # Both responses were billed and both are counted.
    assert meta.responses == 2
    assert meta.rate_limits.credits_consumed == 1


def test_retried_attempts_count_and_the_status_refresh_does_not(
    respx_mock, real_headers, monkeypatch
):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    monkeypatch.setattr(
        API_STATUS_DATA, "_trigger_async_refresh", lambda c: API_STATUS_DATA.refresh(c)
    )
    respx_mock.get(PRICES_URL).mock(
        side_effect=[
            httpx.Response(
                503, json={}, headers=credit_headers(0, 99, request_id="try-1")
            ),
            httpx.Response(
                200,
                json=prices_body(),
                headers=credit_headers(1, 98, request_id="try-2"),
            ),
        ]
    )

    prices = real_headers.stocks.prices("AAPL", output_format=OutputFormat.INTERNAL)

    status_calls = [c for c in respx_mock.calls if c.request.url.path == "/status/"]
    assert status_calls, "the retry did consult the status cache"
    meta = get_meta(prices)
    assert meta.responses == 2
    assert meta.status_code == 200
    assert meta.request_id == "try-2"
    assert meta.rate_limits.credits_consumed == 1
    assert meta.rate_limits.credits_remaining == 98


def test_a_retried_symbol_counts_its_attempts_and_the_others_run_once(
    load_json, respx_mock, real_headers, monkeypatch
):
    """Issue #83: the per-request retry keeps every attempt in the call's
    metadata while the healthy symbol is fetched (and billed) once."""
    monkeypatch.setattr("time.sleep", lambda *_: None)
    monkeypatch.setattr(
        API_STATUS_DATA, "_trigger_async_refresh", lambda c: API_STATUS_DATA.refresh(c)
    )
    quotes = load_json("options_quotes_response_200")
    good = respx_mock.get(QUOTES_URL + "AAPL250117C00150000/").respond(
        json=quotes, headers=credit_headers(1, 99, request_id="good")
    )
    bad = respx_mock.get(QUOTES_URL + "AAPL250117P00150000/").mock(
        side_effect=[
            httpx.Response(
                503, json={}, headers=credit_headers(0, 99, request_id="bad-1")
            ),
            httpx.Response(
                200, json=quotes, headers=credit_headers(1, 98, request_id="bad-2")
            ),
        ]
    )

    result = real_headers.options.quotes(
        ["AAPL250117C00150000", "AAPL250117P00150000"],
        output_format=OutputFormat.INTERNAL,
    )

    assert (good.call_count, bad.call_count) == (1, 2)
    meta = get_meta(result)
    assert meta.responses == 3
    assert meta.rate_limits.credits_consumed == 2
    assert meta.rate_limits.credits_remaining == 98
    assert len(result.optionSymbol) == 2 * len(quotes["optionSymbol"])


def test_a_call_whose_every_attempt_failed_reports_the_last_response(
    respx_mock, real_headers, monkeypatch
):
    """No usable response to speak for the call, so the fallback applies: the
    exception carries the real failure, not an invented success."""
    monkeypatch.setattr("time.sleep", lambda *_: None)
    monkeypatch.setattr(
        API_STATUS_DATA, "_trigger_async_refresh", lambda c: API_STATUS_DATA.refresh(c)
    )
    respx_mock.get(PRICES_URL).mock(
        side_effect=[
            httpx.Response(
                503, json={}, headers=credit_headers(0, 99, request_id=f"try-{n}")
            )
            for n in range(1, real_headers.max_retries + 2)
        ]
    )

    with pytest.raises(marketdata.ServerError) as exc_info:
        real_headers.stocks.prices("AAPL", output_format=OutputFormat.INTERNAL)

    meta = get_meta(exc_info.value)
    assert meta.status_code == 503
    assert meta.request_id == f"try-{real_headers.max_retries + 1}"
    assert meta.responses == real_headers.max_retries + 1


def test_utilities_without_credit_headers_still_carry_the_meta(
    load_json, respx_mock, client
):
    respx_mock.get(STATUS_URL).respond(
        json=load_json("utilities_status_response_200"),
        status_code=200,
        headers={"cf-ray": "status-1"},
    )
    client.__dict__.pop("_extract_rate_limits", None)

    statuses = client.utilities.status(output_format=OutputFormat.INTERNAL)

    meta = get_meta(statuses)
    assert meta.request_id == "status-1"
    assert meta.status_code == 200
    assert meta.rate_limits is None


def test_every_response_logs_its_credits_at_debug(respx_mock, real_headers):
    respx_mock.get(PRICES_URL).respond(
        json=prices_body(), status_code=200, headers=credit_headers(3, 97)
    )
    with patch.object(real_headers.logger, "debug") as debug:
        real_headers.stocks.prices("AAPL", output_format=OutputFormat.JSON)

    lines = [str(call.args[0]) for call in debug.call_args_list]
    assert any(
        line.startswith("Credits: 3 consumed, 97/100 remaining") for line in lines
    )


def test_the_client_has_no_public_rate_limits_snapshot(client):
    assert not hasattr(client, "rate_limits")


def test_meta_is_exported_from_the_package_root():
    assert marketdata.get_meta is get_meta
    assert marketdata.ResponseMeta is ResponseMeta
    assert marketdata.UserRateLimits is UserRateLimits
    for name in ("ResponseMeta", "get_meta", "UserRateLimits"):
        assert name in marketdata.__all__


# ---------------------------------------------------------------- unit


def limits(consumed, remaining, reset=RESET, limit=100):
    return UserRateLimits(
        credit_limit=limit,
        credits_remaining=remaining,
        reset_time=reset,
        credits_consumed=consumed,
    )


def test_attach_and_get_meta_on_plain_values():
    meta = ResponseMeta(status_code=200, request_id=None, rate_limits=None)

    assert attach_meta(None, meta) is None
    assert get_meta(None) is None
    assert get_meta("plain") is None
    assert get_meta(object()) is None
    wrapped = attach_meta([1, 2], meta)
    assert wrapped == [1, 2] and get_meta(wrapped) is meta
    assert get_meta(attach_meta({"a": 1}, meta)) is meta
    assert get_meta(attach_meta("out.csv", meta)) is meta
    # No `__dict__` and no weak references: returned untouched, nothing to read.
    plain = object()
    assert attach_meta(plain, meta) is plain
    assert get_meta(plain) is None


def test_a_model_keeps_its_metadata_through_copy_deepcopy_and_pickle(
    respx_mock, real_headers
):
    """A single-object model carries its metadata in its own namespace, so a
    copy, a deep copy and a pickle of it carry the metadata too. The metadata
    is not a field: equality and ``asdict`` still see the model alone."""
    respx_mock.get(EXPIRATIONS_URL).respond(
        json={"s": "ok", "expirations": ["2025-01-17"], "updated": RESET},
        status_code=200,
        headers=credit_headers(1, 99, request_id="single-1"),
    )
    expirations = real_headers.options.expirations(
        "AAPL", output_format=OutputFormat.INTERNAL
    )
    meta = get_meta(expirations)

    for twin in (
        copy.copy(expirations),
        copy.deepcopy(expirations),
        pickle.loads(pickle.dumps(expirations)),
    ):
        assert twin == expirations
        assert get_meta(twin) == meta
    assert meta.request_id == "single-1"
    assert list(dataclasses.asdict(expirations)) == ["s", "expirations", "updated"]


def test_a_model_without_a_namespace_carries_nothing():
    """A slotted object without a ``__weakref__`` slot has neither a
    ``__dict__`` nor weak references: it comes back as it is, and there is
    nothing to read back."""

    @dataclass(slots=True)
    class Slotted:
        x: int

    meta = ResponseMeta(status_code=200, request_id=None, rate_limits=None)
    model = Slotted(1)

    assert attach_meta(model, meta) is model
    assert get_meta(model) is None


def test_a_slotted_object_that_takes_weak_references_carries_the_metadata():
    """An object with no ``__dict__`` that can be weak-referenced carries the
    metadata while it lives, and its entry leaves with it."""

    class Slotted:
        __slots__ = ("x", "__weakref__")

        def __init__(self, x: int) -> None:
            self.x = x

    meta = ResponseMeta(status_code=200, request_id=None, rate_limits=None)
    model = Slotted(1)
    key = id(model)

    assert attach_meta(model, meta) is model
    assert get_meta(model) is meta
    assert key in marketdata.meta._registry

    del model
    gc.collect()
    assert key not in marketdata.meta._registry


def test_merge_sums_credits_and_keeps_the_newest_window():
    first = ResponseMeta(200, "r1", limits(2, 98, reset=RESET))
    late = ResponseMeta(200, "r2", limits(3, 40, reset=RESET - 3600))  # old window
    last = ResponseMeta(203, "r3", limits(4, 90, reset=RESET + 3600, limit=200))

    merged = ResponseMeta._merge([first, late, last])

    assert merged.responses == 3
    assert merged.status_code == 203 and merged.request_id == "r3"
    # Every response was billed, whichever window billed it.
    assert merged.rate_limits.credits_consumed == 9
    # The balance belongs to the newest window: 40 and 98 are counts of
    # windows that have already closed.
    assert merged.rate_limits.credits_remaining == 90
    assert merged.rate_limits.credit_limit == 200
    assert merged.rate_limits.reset_time == last.rate_limits.reset_time


def test_merge_takes_the_lowest_balance_inside_the_newest_window():
    """Two responses of the same window, recorded out of order."""
    first = ResponseMeta(200, "r1", limits(2, 98, reset=RESET))
    second = ResponseMeta(200, "r2", limits(3, 95, reset=RESET))

    merged = ResponseMeta._merge([second, first])

    assert merged.rate_limits.credits_remaining == 95
    assert merged.rate_limits.credits_consumed == 5


def test_merge_does_not_carry_a_closed_window_balance_across_a_reset():
    """A 503 before the reset, retried successfully after it."""
    before = ResponseMeta(503, "r1", limits(0, 2, reset=RESET))
    after = ResponseMeta(200, "r2", limits(1, 99, reset=RESET + 60))

    merged = ResponseMeta._merge([before, after])

    assert merged.rate_limits.credits_remaining == 99
    assert merged.rate_limits.reset_time == after.rate_limits.reset_time
    assert merged.rate_limits.credits_consumed == 1


def test_merge_without_credit_headers_has_no_rate_limits():
    metas = [ResponseMeta(200, "a", None), ResponseMeta(200, "b", None)]

    merged = ResponseMeta._merge(metas)

    assert merged.rate_limits is None
    assert merged.responses == 2
    assert merged.request_id == "b"


def test_merge_speaks_for_the_last_response_that_could_have_contributed():
    """A 200 and a 404 `no_data`, recorded in either order."""
    empty = ResponseMeta(404, "no-data", limits(0, 99))
    good = ResponseMeta(200, "has-data", limits(1, 98))

    assert ResponseMeta._merge([good, empty]).request_id == "has-data"
    assert ResponseMeta._merge([empty, good]).request_id == "has-data"
    for order in ([good, empty], [empty, good]):
        merged = ResponseMeta._merge(order)
        assert merged.status_code == 200
        assert merged.responses == 2


def test_merge_falls_back_to_the_last_response_when_none_was_usable():
    first = ResponseMeta(503, "try-1", limits(0, 99))
    second = ResponseMeta(503, "try-2", limits(0, 99))

    merged = ResponseMeta._merge([first, second])

    assert merged.status_code == 503
    assert merged.request_id == "try-2"
    assert merged.responses == 2


def test_merge_accepts_a_203_as_a_usable_answer():
    partial = ResponseMeta(203, "partial", limits(1, 98))
    empty = ResponseMeta(404, "no-data", limits(0, 99))

    assert ResponseMeta._merge([partial, empty]).request_id == "partial"


def test_merge_prefers_a_204_to_a_404_when_no_answer_has_data():
    """A cache miss can be asked again live, so it speaks for the call."""
    missing = ResponseMeta(404, "no-data", limits(0, 99))
    uncached = ResponseMeta(204, "cache-miss", limits(0, 99), cache_miss=True)

    for order in ([missing, uncached], [uncached, missing]):
        merged = ResponseMeta._merge(order)
        assert (merged.status_code, merged.request_id) == (204, "cache-miss")
        assert merged.cache_miss is True


def test_merge_prefers_an_answer_with_data_to_a_204():
    uncached = ResponseMeta(204, "cache-miss", limits(0, 99), cache_miss=True)
    cached = ResponseMeta(203, "cache-hit", limits(1, 98))

    for order in ([cached, uncached], [uncached, cached]):
        merged = ResponseMeta._merge(order)
        assert (merged.status_code, merged.request_id) == (203, "cache-hit")
        assert merged.cache_miss is True


def test_merge_of_answers_without_a_204_is_no_cache_miss():
    missing = ResponseMeta(404, "no-data", limits(0, 99))
    cached = ResponseMeta(203, "cache-hit", limits(1, 98))

    assert ResponseMeta._merge([missing, cached]).cache_miss is False


def test_merge_of_nothing_is_a_value_error():
    with pytest.raises(ValueError, match="empty list"):
        ResponseMeta._merge([])


@pytest.mark.parametrize(
    ("output_format", "library"),
    [
        (OutputFormat.INTERNAL, None),
        (OutputFormat.JSON, None),
        (OutputFormat.CSV, None),
        (OutputFormat.DATAFRAME, "pandas"),
        (OutputFormat.DATAFRAME, "polars"),
    ],
)
@pytest.mark.parametrize(
    "sent, reason", [("", "blank"), ("   ", "spaces"), (None, "absent")]
)
def test_a_request_id_the_api_sent_blank_reads_as_no_id(
    respx_mock, real_headers, sent, reason, output_format, library, tmp_path
):
    """A blank, whitespace-only or absent `cf-ray` reads as `None`."""
    client = real_headers
    headers = credit_headers(1, 99)
    if sent is None:
        del headers["cf-ray"]
    else:
        headers["cf-ray"] = sent
    respx_mock.get(PRICES_URL).respond(
        json=prices_body(), status_code=200, headers=headers
    )
    kwargs = {"output_format": output_format}
    if output_format == OutputFormat.CSV:
        kwargs["filename"] = str(tmp_path / "p.csv")

    with patch(
        "marketdata.output_handlers.DATAFRAME_HANDLERS_PRIORITY", [library or "pandas"]
    ):
        result = client.stocks.prices("AAPL", **kwargs)

    assert get_meta(result).request_id is None, reason
