import datetime
import pathlib
from decimal import Decimal
from unittest.mock import patch

import pytest
import pytz
from freezegun import freeze_time

from marketdata.exceptions import ServerError
from marketdata.input_types.base import DateFormat, OutputFormat
from marketdata.output_handlers import get_dataframe_output_handler
from marketdata.output_types.stocks_earnings import (
    StockEarnings,
    StockEarningsHumanReadable,
)
from src.tests.conftest import assert_failed_answer, load_api_status


def test_stock_earnings_str():
    timestamp = int(
        datetime.datetime(
            2025, 1, 1, 0, 0, 0, 0, pytz.timezone("US/Eastern")
        ).timestamp()
    )
    instance = StockEarnings(
        s="ok",
        symbol=["AAPL"],
        fiscalYear=[2023],
        fiscalQuarter=[1],
        date=[timestamp],
        reportDate=[timestamp],
        reportTime=["after close"],
        currency=["USD"],
        reportedEPS=[1.88],
        estimatedEPS=[1.94],
        surpriseEPS=[-0.06],
        surpriseEPSpct=[-3.0928],
        updated=[timestamp],
    )
    assert isinstance(str(instance), str)


def test_stock_earnings_human_readable_str():
    timestamp = int(
        datetime.datetime(
            2025, 1, 1, 0, 0, 0, 0, pytz.timezone("US/Eastern")
        ).timestamp()
    )
    instance = StockEarningsHumanReadable(
        Symbol=["AAPL"],
        Fiscal_Year=[2023],
        Fiscal_Quarter=[1],
        Date=[timestamp],
        Report_Date=[timestamp],
        Report_Time=["after close"],
        Currency=["USD"],
        Reported_EPS=[1.88],
        Estimated_EPS=[1.94],
        Surprise_EPS=[-0.06],
        Surprise_EPS_Percent=[-3.0928],
        Updated=[timestamp],
    )
    assert isinstance(str(instance), str)


def test_get_stocks_earnings_response_200_internal(load_json, respx_mock, client):
    mock_data = load_json("stocks_earnings_response_200")
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )
    earnings = client.stocks.earnings(
        symbol="AAPL", output_format=OutputFormat.INTERNAL
    )
    assert earnings.symbol == ["AAPL", "AAPL"]
    assert earnings.fiscalYear == [2026, 2026]
    assert earnings.fiscalQuarter == [1, 2]
    assert earnings.date == [
        datetime.datetime.fromtimestamp(1767157200, tz=pytz.timezone("US/Eastern")),
        datetime.datetime.fromtimestamp(1774929600, tz=pytz.timezone("US/Eastern")),
    ]
    assert earnings.reportDate == [
        datetime.datetime.fromtimestamp(1769576400, tz=pytz.timezone("US/Eastern")),
        datetime.datetime.fromtimestamp(1777435200, tz=pytz.timezone("US/Eastern")),
    ]
    assert earnings.reportTime == ["after close", "before open"]
    assert earnings.currency == ["USD", None]
    assert earnings.reportedEPS == [None, None]
    assert earnings.estimatedEPS == [Decimal("2.67"), None]
    assert earnings.surpriseEPS == [None, None]
    assert earnings.surpriseEPSpct == [None, None]
    assert earnings.updated == [
        datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
        datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
    ]


def test_get_stocks_earnings_response_200_json(load_json, respx_mock, client):
    mock_data = load_json("stocks_earnings_response_200")
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )
    earnings = client.stocks.earnings(symbol="AAPL", output_format=OutputFormat.JSON)
    assert earnings == mock_data


def test_get_stocks_earnings_human_response_200(load_json, respx_mock, client):
    mock_data = load_json("stocks_earnings_human_response_200")
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )
    earnings = client.stocks.earnings(
        symbol="AAPL", output_format=OutputFormat.INTERNAL, use_human_readable=True
    )
    assert earnings.Symbol == ["AAPL", "AAPL"]
    assert earnings.Fiscal_Year == [2026, 2026]
    assert earnings.Fiscal_Quarter == [1, 2]
    assert earnings.Date == [
        datetime.datetime.fromtimestamp(1767157200, tz=pytz.timezone("US/Eastern")),
        datetime.datetime.fromtimestamp(1774929600, tz=pytz.timezone("US/Eastern")),
    ]
    assert earnings.Report_Date == [
        datetime.datetime.fromtimestamp(1769576400, tz=pytz.timezone("US/Eastern")),
        datetime.datetime.fromtimestamp(1777435200, tz=pytz.timezone("US/Eastern")),
    ]
    assert earnings.Report_Time == ["after close", "before open"]
    assert earnings.Currency == ["USD", None]
    assert earnings.Reported_EPS == [None, None]
    assert earnings.Estimated_EPS == [Decimal("2.67"), None]
    assert earnings.Surprise_EPS == [None, None]
    assert earnings.Surprise_EPS_Percent == [None, None]
    assert earnings.Updated == [
        datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
        datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
    ]


def test_get_stocks_earnings_response_200_dataframe_pandas(
    load_json, respx_mock, client
):
    with patch(
        "marketdata.output_handlers.DATAFRAME_HANDLERS_PRIORITY",
        ["pandas"],
    ):
        mock_data = load_json("stocks_earnings_response_200")
        respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
            json=mock_data,
            status_code=200,
        )
        earnings = client.stocks.earnings(
            symbol="AAPL", output_format=OutputFormat.DATAFRAME
        )
        assert earnings.index.tolist() == ["AAPL", "AAPL"]
        assert earnings["fiscalYear"].tolist() == [2026, 2026]
        assert earnings["fiscalQuarter"].tolist() == [1, 2]
        expected_date = [
            datetime.datetime.fromtimestamp(1767157200, tz=pytz.timezone("US/Eastern")),
            datetime.datetime.fromtimestamp(1774929600, tz=pytz.timezone("US/Eastern")),
        ]
        expected_report_date = [
            datetime.datetime.fromtimestamp(1769576400, tz=pytz.timezone("US/Eastern")),
            datetime.datetime.fromtimestamp(1777435200, tz=pytz.timezone("US/Eastern")),
        ]
        assert earnings["date"].tolist() == expected_date
        assert earnings["reportDate"].tolist() == expected_report_date
        assert earnings["reportTime"].tolist() == ["after close", "before open"]
        assert earnings["currency"].tolist() == ["USD", None]
        for column in ("reportedEPS", "surpriseEPS", "surpriseEPSpct"):
            assert earnings[column].dtype == "float64"
            assert earnings[column].isna().all()
        expected_updated = [
            datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
            datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
        ]
        assert earnings["updated"].tolist() == expected_updated


def test_get_stocks_earnings_response_200_dataframe_polars(
    load_json, respx_mock, client
):
    with patch(
        "marketdata.output_handlers.DATAFRAME_HANDLERS_PRIORITY",
        ["polars"],
    ):
        mock_data = load_json("stocks_earnings_response_200")
        respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
            json=mock_data,
            status_code=200,
        )
        earnings = client.stocks.earnings(
            symbol="AAPL", output_format=OutputFormat.DATAFRAME
        )
        assert earnings["symbol"].to_list() == ["AAPL", "AAPL"]
        assert earnings["fiscalYear"].to_list() == [2026, 2026]
        assert earnings["fiscalQuarter"].to_list() == [1, 2]
        expected_date = [
            datetime.datetime.fromtimestamp(1767157200, tz=pytz.timezone("US/Eastern")),
            datetime.datetime.fromtimestamp(1774929600, tz=pytz.timezone("US/Eastern")),
        ]
        expected_report_date = [
            datetime.datetime.fromtimestamp(1769576400, tz=pytz.timezone("US/Eastern")),
            datetime.datetime.fromtimestamp(1777435200, tz=pytz.timezone("US/Eastern")),
        ]
        assert earnings["date"].to_list() == expected_date
        assert earnings["reportDate"].to_list() == expected_report_date
        assert earnings["reportTime"].to_list() == ["after close", "before open"]
        assert earnings["currency"].to_list() == ["USD", None]
        assert earnings["reportedEPS"].to_list() == [None, None]
        assert earnings["surpriseEPS"].to_list() == [None, None]
        assert earnings["surpriseEPSpct"].to_list() == [None, None]
        expected_updated = [
            datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
            datetime.datetime.fromtimestamp(1765861200, tz=pytz.timezone("US/Eastern")),
        ]
        assert earnings["updated"].to_list() == expected_updated


def test_get_stocks_earnings_response_bad_status_code(respx_mock, client):
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json={"errmsg": "Test error message"},
        status_code=501,
    )
    with pytest.raises(ServerError) as exc_info:
        client.stocks.earnings(symbol="AAPL")
    assert exc_info.value.message == "Test error message"


def test_get_stocks_earnings_status_offline(respx_mock, client):
    mock_data = {
        "s": "ok",
        "service": ["/v1/stocks/earnings/"],
        "status": ["offline"],
        "online": [False],
        "uptimePct30d": [0],
        "uptimePct90d": [0],
        "updated": [0],
    }
    respx_mock.get("https://api.marketdata.app/status/").respond(
        json=mock_data,
        status_code=200,
    )
    load_api_status(client)
    route = respx_mock.get(
        "https://api.marketdata.app/v1/stocks/earnings/AAPL/"
    ).respond(
        json={},
        status_code=501,
    )
    with pytest.raises(ServerError) as exc_info:
        client.stocks.earnings(symbol="AAPL")
    assert route.call_count == 1
    assert_failed_answer(
        exc_info.value, 501, "https://api.marketdata.app/v1/stocks/earnings/AAPL/", "{}"
    )


def test_get_stocks_earnings_response_200_csv(respx_mock, client):
    """A CSV answer whose header names the resource's columns is written to
    the file as it came."""
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        text="symbol,fiscalYear,fiscalQuarter\nAAPL,2026,1\n",
        status_code=200,
    )
    output = client.stocks.earnings(
        symbol="AAPL", output_format=OutputFormat.CSV, filename="test.csv"
    )
    assert (
        pathlib.Path(output).read_text()
        == "symbol,fiscalYear,fiscalQuarter\nAAPL,2026,1\n"
    )


def test_earnings_internal_reads_timestamp_dates_as_us_eastern_midnight(
    load_json, respx_mock, client
):
    """Under `dateformat=timestamp` the API sends these dates as the day alone;
    the model reads each as midnight of that day in US/Eastern, the instant the
    default format gives."""
    eastern = pytz.timezone("US/Eastern")
    body = load_json("stocks_earnings_response_200")
    for key in ("date", "reportDate", "updated"):
        body[key] = [
            datetime.datetime.fromtimestamp(value, tz=eastern).strftime("%Y-%m-%d")
            for value in body[key]
        ]
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json=body, status_code=200
    )

    earnings = client.stocks.earnings(
        symbol="AAPL",
        output_format=OutputFormat.INTERNAL,
        date_format=DateFormat.TIMESTAMP,
    )

    fixture = load_json("stocks_earnings_response_200")
    for key in ("date", "reportDate", "updated"):
        expected = [
            datetime.datetime.fromtimestamp(value, tz=eastern) for value in fixture[key]
        ]
        assert getattr(earnings, key) == expected
        assert all(moment.tzinfo is not None for moment in getattr(earnings, key))


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        pytest.param(199_999, (2447, 7, 29, 0, 0, 0), id="last-serial"),
        pytest.param(200_000, (1970, 1, 3, 2, 33, 20), id="first-unix-second"),
    ],
)
def test_earnings_internal_reads_numbers_with_the_api_serial_boundary(
    number, expected, load_json, respx_mock, client
):
    """The API reads ``10000 <= n < 200000`` as a spreadsheet serial and 200000
    as Unix seconds, and the model reads the same number the same way."""
    body = load_json("stocks_earnings_response_200")
    body["date"] = [number] * len(body["date"])
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json=body, status_code=200
    )

    earnings = client.stocks.earnings(
        symbol="AAPL", output_format=OutputFormat.INTERNAL
    )

    moment = pytz.timezone("US/Eastern").localize(datetime.datetime(*expected))
    assert earnings.date == [moment] * len(body["date"])
    assert all(date.utcoffset() == moment.utcoffset() for date in earnings.date)


def test_earnings_internal_reads_a_string_of_digits_as_a_number(
    load_json, respx_mock, client
):
    """``"20240101"`` is Unix seconds for the API, which reads a number before
    a date, and for the model on every Python, although Python 3.11+ would
    read the same text as an ISO date."""
    body = load_json("stocks_earnings_response_200")
    body["date"] = ["20240101"] * len(body["date"])
    respx_mock.get("https://api.marketdata.app/v1/stocks/earnings/AAPL/").respond(
        json=body, status_code=200
    )

    earnings = client.stocks.earnings(
        symbol="AAPL", output_format=OutputFormat.INTERNAL
    )

    moment = datetime.datetime.fromtimestamp(20_240_101, tz=pytz.timezone("US/Eastern"))
    assert earnings.date == [moment] * len(body["date"])
    assert all(date.utcoffset() == moment.utcoffset() for date in earnings.date)


EARNINGS_URL = "https://api.marketdata.app/v1/stocks/earnings/AAPL/"
EARNINGS_CSV = "symbol,fiscalYear,fiscalQuarter\nAAPL,2026,1\n"
EVERY_FORMAT = pytest.mark.parametrize(
    "output_format",
    [
        OutputFormat.INTERNAL,
        OutputFormat.JSON,
        OutputFormat.CSV,
        OutputFormat.DATAFRAME,
    ],
)


def _answer_earnings(respx_mock, load_json, output_format):
    """Mock a 200 earnings answer in the shape `output_format` asks for.

    Args:
        respx_mock: The respx router of the test.
        load_json: The fixture loader.
        output_format: The format the call asks for.

    Returns:
        The keyword arguments the call needs for that format.
    """
    route = respx_mock.get(EARNINGS_URL)
    if output_format == OutputFormat.DATAFRAME:
        # The first import of pandas overflows the stack under a frozen clock.
        get_dataframe_output_handler()
    if output_format == OutputFormat.CSV:
        route.respond(text=EARNINGS_CSV, status_code=200)
        return {"filename": "earnings.csv"}
    route.respond(json=load_json("stocks_earnings_response_200"), status_code=200)
    return {}


@EVERY_FORMAT
def test_a_bare_countback_ends_today_in_us_eastern(
    load_json, respx_mock, client, output_format
):
    """Send `to` as today's US/Eastern date with a `countback` and no other bound.

    Args:
        output_format: The format the call asks for.
    """
    extra = _answer_earnings(respx_mock, load_json, output_format)

    with freeze_time("2026-12-01 03:30:00"):
        client.stocks.earnings(
            "AAPL", countback=4, output_format=output_format, **extra
        )

    params = respx_mock.calls.last.request.url.params
    assert params["countback"] == "4"
    assert params["to"] == "2026-11-30"
    assert "from" not in params
    assert "date" not in params


@EVERY_FORMAT
@pytest.mark.parametrize(
    ("bound", "sent"),
    [
        ({"to_date": datetime.date(2025, 12, 31)}, {"to": "2025-12-31"}),
        ({"from_date": datetime.date(2025, 1, 1)}, {"from": "2025-01-01"}),
        ({"date": datetime.date(2026, 1, 29)}, {"date": "2026-01-29"}),
    ],
    ids=["to", "from", "date"],
)
def test_a_countback_with_a_bound_of_its_own_is_sent_unchanged(
    load_json, respx_mock, client, bound, sent, output_format
):
    """Send the caller's own `to`, `from` or `date` and add no other bound.

    Args:
        bound: The bound the caller gives with `countback`.
        sent: The query parameters that bound must produce.
        output_format: The format the call asks for.
    """
    extra = _answer_earnings(respx_mock, load_json, output_format)

    with freeze_time("2026-12-01 03:30:00"):
        client.stocks.earnings(
            "AAPL", countback=4, output_format=output_format, **bound, **extra
        )

    params = respx_mock.calls.last.request.url.params
    bounds = {k: v for k, v in params.items() if k in ("to", "from", "date")}
    assert bounds == sent
    assert params["countback"] == "4"


def test_no_countback_sends_no_bound(load_json, respx_mock, client):
    """Leave a call without `countback` to the API's default window."""
    _answer_earnings(respx_mock, load_json, OutputFormat.JSON)

    client.stocks.earnings("AAPL", output_format=OutputFormat.JSON)

    params = respx_mock.calls.last.request.url.params
    assert not {"to", "from", "date", "countback"} & set(params)
