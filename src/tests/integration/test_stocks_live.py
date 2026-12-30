"""Live tests for the stocks resource: prices, quotes, candles, earnings, news."""

import datetime
import pathlib
from decimal import Decimal

import pytest
from freezegun import freeze_time

from marketdata import (
    BadRequestError,
    MarketDataClient,
    Mode,
    OutputFormat,
    get_meta,
)
from marketdata.output_types.stocks_candles import StockCandle
from marketdata.output_types.stocks_earnings import StockEarnings
from marketdata.output_types.stocks_news import StockNews
from marketdata.output_types.stocks_prices import StockPrice
from marketdata.output_types.stocks_quotes import StockQuote

SYMBOL = "AAPL"
LATEST_REPORTS_ON_2026_11_30 = [
    (2026, 1, datetime.date(2026, 1, 29)),
    (2026, 2, datetime.date(2026, 4, 30)),
    (2026, 3, datetime.date(2026, 7, 30)),
    (2026, 4, datetime.date(2026, 11, 2)),
]

EARNINGS_LIST_FIELDS = (
    "fiscalYear",
    "fiscalQuarter",
    "date",
    "reportDate",
    "reportTime",
    "currency",
    "reportedEPS",
    "estimatedEPS",
    "surpriseEPS",
    "surpriseEPSpct",
    "updated",
)


def _last_weekend() -> tuple[datetime.date, datetime.date]:
    today = datetime.date.today()
    days_since_saturday = (today.weekday() + 2) % 7 or 7
    saturday = today - datetime.timedelta(days=days_since_saturday)
    return saturday, saturday + datetime.timedelta(days=1)


def test_prices_return_expected_shape(live_client: MarketDataClient):
    prices = live_client.stocks.prices(SYMBOL, output_format=OutputFormat.INTERNAL)

    assert isinstance(prices, list), prices
    assert len(prices) == 1
    price = prices[0]
    assert isinstance(price, StockPrice)
    assert price.symbol == SYMBOL
    assert price.mid > 0
    # Money is exact (#50); a percentage stays a float.
    assert isinstance(price.mid, Decimal)
    assert isinstance(price.change, Decimal)
    assert isinstance(price.changepct, float)
    assert isinstance(price.updated, datetime.datetime)
    assert price.updated.tzinfo is not None


def test_quotes_return_expected_shape(live_client: MarketDataClient):
    quotes = live_client.stocks.quotes(SYMBOL, output_format=OutputFormat.INTERNAL)

    assert isinstance(quotes, list), quotes
    assert len(quotes) == 1
    quote = quotes[0]
    assert isinstance(quote, StockQuote)
    assert quote.symbol == SYMBOL
    assert quote.last > 0
    # Outside market hours bid/ask can be 0, so only their ordering is a contract.
    assert 0 <= quote.bid <= quote.ask
    assert quote.mid >= 0
    assert all(
        isinstance(price, Decimal)
        for price in (quote.bid, quote.ask, quote.mid, quote.last)
    )
    assert isinstance(quote.bidSize, int) and quote.bidSize >= 0
    assert isinstance(quote.askSize, int) and quote.askSize >= 0
    assert isinstance(quote.volume, int) and quote.volume >= 0
    assert isinstance(quote.updated, datetime.datetime)


@pytest.mark.parametrize(
    ("human", "fields"),
    [
        (False, ("fiftyTwoWeekHigh", "fiftyTwoWeekLow")),
        (True, ("Fifty_Two_Week_High", "Fifty_Two_Week_Low")),
    ],
    ids=["plain", "human"],
)
def test_quotes_carry_the_52_week_range_when_asked_for(
    live_client: MarketDataClient, human, fields
):
    """INTERNAL output holds each 52-week bound as a positive Decimal or None,
    with low <= high when both are present."""
    quotes = live_client.stocks.quotes(
        SYMBOL,
        use_52_week=True,
        use_human_readable=human,
        output_format=OutputFormat.INTERNAL,
    )

    assert len(quotes) == 1
    high, low = (getattr(quotes[0], field) for field in fields)
    bounds = (high, low)
    assert all(bound is None or isinstance(bound, Decimal) for bound in bounds), bounds
    if low == 0:
        pytest.xfail(
            "the API answers 52weekLow 0 before the open (MarketData-App/api#474)"
        )
    assert all(bound is None or bound > 0 for bound in bounds), bounds
    if high is not None and low is not None:
        assert low <= high


def test_daily_candles_return_expected_shape(live_client: MarketDataClient):
    candles = live_client.stocks.candles(
        SYMBOL, resolution="D", countback=5, output_format=OutputFormat.INTERNAL
    )

    assert isinstance(candles, list), candles
    assert len(candles) == 5
    assert all(isinstance(candle, StockCandle) for candle in candles)

    stamps = [candle.t for candle in candles]
    assert all(isinstance(stamp, datetime.datetime) for stamp in stamps)
    assert stamps == sorted(stamps)
    assert len(set(stamps)) == len(stamps)
    for candle in candles:
        assert candle.l > 0
        assert candle.l <= candle.o <= candle.h
        assert candle.l <= candle.c <= candle.h
        assert isinstance(candle.v, int) and candle.v > 0
        assert all(
            isinstance(price, Decimal)
            for price in (candle.o, candle.h, candle.l, candle.c)
        )


def test_long_intraday_range_has_no_duplicate_bars_at_chunk_boundaries(
    live_client: MarketDataClient,
):
    """Live witness for #51: an intraday range longer than a year is fetched
    in year-sized chunks. The API treats a date-only `to=` as inclusive, so
    chunks that shared their boundary day returned that day twice."""
    today = datetime.date.today()

    candles = live_client.stocks.candles(
        SYMBOL,
        resolution="H",
        from_date=today - datetime.timedelta(days=400),
        to_date=today,
        output_format=OutputFormat.INTERNAL,
    )

    assert isinstance(candles, list), candles
    stamps = [candle.t for candle in candles]
    # Roughly seven hourly bars per session over 250+ sessions.
    assert len(stamps) > 1000
    assert len(set(stamps)) == len(stamps), "duplicate bars at a chunk boundary"
    assert stamps == sorted(stamps)


def test_earnings_return_expected_shape(live_client: MarketDataClient):
    earnings = live_client.stocks.earnings(
        SYMBOL, countback=4, output_format=OutputFormat.INTERNAL
    )

    assert isinstance(earnings, StockEarnings), earnings
    assert earnings.s == "ok"
    reports = len(earnings.symbol)
    assert reports >= 1

    # Column-oriented payload: every field is a list of the same length.
    for field in EARNINGS_LIST_FIELDS:
        assert len(getattr(earnings, field)) == reports, field

    assert set(earnings.symbol) == {SYMBOL}
    assert all(isinstance(year, int) and year >= 2000 for year in earnings.fiscalYear)
    assert all(quarter in (1, 2, 3, 4) for quarter in earnings.fiscalQuarter)
    assert all(isinstance(day, datetime.datetime) for day in earnings.reportDate)
    assert all(isinstance(day, datetime.datetime) for day in earnings.updated)
    eps = earnings.reportedEPS + earnings.estimatedEPS + earnings.surpriseEPS
    assert all(isinstance(value, Decimal) for value in eps if value is not None)
    assert not any(isinstance(pct, Decimal) for pct in earnings.surpriseEPSpct)


def test_earnings_bare_countback_returns_the_latest_reports(
    live_client: MarketDataClient,
):
    """Return the `countback` latest reports up to today, with today held fixed.

    The clock starts at noon of 2026-11-30 in US/Eastern and ticks from there,
    so every run sends the same `to` and gets the same four reports.
    """
    with freeze_time("2026-11-30 17:00:00", tick=True):
        earnings = live_client.stocks.earnings(
            SYMBOL, countback=4, output_format=OutputFormat.INTERNAL
        )

    assert earnings.s == "ok"
    reports = [
        (year, quarter, day.date())
        for year, quarter, day in zip(
            earnings.fiscalYear, earnings.fiscalQuarter, earnings.reportDate
        )
    ]
    assert reports == LATEST_REPORTS_ON_2026_11_30


def test_news_return_expected_shape(live_client: MarketDataClient):
    news = live_client.stocks.news(
        SYMBOL, countback=1, output_format=OutputFormat.INTERNAL
    )

    assert isinstance(news, list), news
    assert len(news) == 1
    item = news[0]
    assert isinstance(item, StockNews)
    assert item.symbol == SYMBOL
    assert item.headline.strip()
    assert item.source.strip()
    assert isinstance(item.publicationDate, datetime.datetime)
    assert isinstance(item.updated, datetime.datetime)


def test_no_data_answer_is_an_empty_result(live_client: MarketDataClient):
    """A valid question with an empty answer (daily candles over a weekend)
    comes back as HTTP 404 with `s: "no_data"`. That is not an error (SDK
    requirements section 9.1): the call returns an empty result."""
    saturday, sunday = _last_weekend()

    candles = live_client.stocks.candles(
        SYMBOL,
        resolution="D",
        from_date=saturday,
        to_date=sunday,
        output_format=OutputFormat.INTERNAL,
    )

    assert candles == []


@pytest.mark.parametrize("output_format", list(OutputFormat))
def test_a_cached_quote_is_a_row_or_an_empty_cache_miss(
    live_client: MarketDataClient, tmp_path: pathlib.Path, output_format: OutputFormat
):
    """A cached quote is one row, or a 204: the empty result with ``cache_miss``.

    In the regular session the answer is a 204, because no cached quote is 999
    days old. Outside it the API serves the last close, whatever the ages are,
    and refuses ``extended=True`` with a 400.
    """
    csv_options = (
        {"filename": tmp_path / "quotes.csv"}
        if output_format == OutputFormat.CSV
        else {}
    )
    result = live_client.stocks.quotes(
        SYMBOL,
        mode=Mode.CACHED,
        minage="999d",
        maxage="999d",
        extended=False,
        output_format=output_format,
        **csv_options,
    )

    if output_format == OutputFormat.CSV:
        lines = pathlib.Path(result).read_text(encoding="utf-8").splitlines()
        rows = len(lines) - 1
    elif output_format == OutputFormat.JSON:
        rows = len(result.get("symbol", []))
    else:
        rows = len(result)

    meta = get_meta(result)
    missed = meta.status_code == 204
    assert (rows, meta.cache_miss) == (0 if missed else 1, missed)


def test_unknown_symbol_is_a_bad_request(live_client: MarketDataClient):
    """The API answers an unknown symbol with 400, not 404: a BadRequestError
    carrying the API's own message."""
    with pytest.raises(BadRequestError) as exc_info:
        live_client.stocks.quotes("ZZZZNOTASYMBOL", output_format=OutputFormat.INTERNAL)

    assert exc_info.value.status_code == 400
    assert exc_info.value.message
