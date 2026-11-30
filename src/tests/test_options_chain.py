import datetime
import pathlib
from decimal import Decimal
from unittest.mock import patch

import pytest
import pytz

from marketdata.exceptions import BadRequestError, ServerError
from marketdata.input_types.base import OutputFormat
from marketdata.input_types.options import OptionsChainInput
from marketdata.output_types.options_chain import (
    OptionsChain,
    OptionsChainHumanReadable,
)
from src.tests.conftest import assert_failed_answer, load_api_status


def test_options_chain_str():
    timestamp = int(
        datetime.datetime(
            2025, 1, 1, 0, 0, 0, 0, pytz.timezone("US/Eastern")
        ).timestamp()
    )

    instance = OptionsChain(
        s="ok",
        optionSymbol=["AAPL"],
        underlying=["AAPL"],
        expiration=[timestamp],
        side=["call"],
        strike=["150"],
        firstTraded=[timestamp],
        dte=["1"],
        updated=[timestamp],
        bid=["150"],
        bidSize=["100"],
        mid=["150"],
        ask=["150"],
        askSize=["100"],
        last=["150"],
        openInterest=["100"],
        volume=["100"],
        inTheMoney=["True"],
        intrinsicValue=["150"],
        extrinsicValue=["150"],
        underlyingPrice=["150"],
        iv=["150"],
        delta=["150"],
        gamma=["150"],
        theta=["150"],
        vega=["150"],
    )

    assert isinstance(str(instance), str)


def test_options_chain_human_readable_str():
    timestamp = int(
        datetime.datetime(
            2025, 1, 1, 0, 0, 0, 0, pytz.timezone("US/Eastern")
        ).timestamp()
    )
    instance = OptionsChainHumanReadable(
        Symbol=["AAPL"],
        Underlying=["AAPL"],
        Expiration_Date=[timestamp],
        Option_Side=["call"],
        Strike=[110],
        First_Traded=[timestamp],
        Days_To_Expiration=[0],
        Date=[timestamp],
        Bid=[167.8],
        Bid_Size=[164],
        Mid=[168.62],
        Ask=[169.45],
        Ask_Size=[25],
        Last=[170.55],
        Open_Interest=[11],
        Volume=[0],
        In_The_Money=[True],
        Intrinsic_Value=[169.2],
        Extrinsic_Value=[0.58],
        Underlying_Price=[279.2],
        IV=[0],
        Delta=[1],
        Gamma=[0],
        Theta=[-0.011],
        Vega=[0],
    )
    assert isinstance(str(instance), str)


def test_get_options_chain_response_200_dataframe_pandas(load_json, respx_mock, client):
    with patch(
        "marketdata.output_handlers.DATAFRAME_HANDLERS_PRIORITY",
        ["pandas"],
    ):
        mock_data = load_json("options_chain_response_200")

        respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
            json=mock_data,
            status_code=200,
        )

        chain = client.options.chain("AAPL", output_format=OutputFormat.DATAFRAME)
        assert "s" not in chain.columns
        assert len(chain) == 75

        assert chain.index.name == "optionSymbol"


def test_get_options_chain_response_200_dataframe_polars(load_json, respx_mock, client):
    with patch(
        "marketdata.output_handlers.DATAFRAME_HANDLERS_PRIORITY",
        ["polars"],
    ):
        mock_data = load_json("options_chain_response_200")

        respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
            json=mock_data,
            status_code=200,
        )
        chain = client.options.chain("AAPL", output_format=OutputFormat.DATAFRAME)
        assert "s" not in chain.columns
        assert len(chain) == 75


def test_get_options_chain_response_200_internal(load_json, respx_mock, client):
    mock_data = load_json("options_chain_response_200")

    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )

    chain = client.options.chain("AAPL", output_format=OutputFormat.INTERNAL)
    assert chain.s == "ok"
    assert len(chain.optionSymbol) == 75
    assert chain.optionSymbol[0] == "AAPL251205C00110000"
    assert chain.underlying[0] == "AAPL"
    assert chain.expiration[0] == datetime.datetime.fromtimestamp(
        1764968400, tz=pytz.timezone("US/Eastern")
    )
    assert chain.side[0] == "call"
    assert chain.strike[0] == 110
    assert chain.firstTraded[0] == datetime.datetime.fromtimestamp(
        1761312600, tz=pytz.timezone("US/Eastern")
    )
    assert chain.dte[0] == 0
    assert chain.updated[0] == datetime.datetime.fromtimestamp(
        1764957099, tz=pytz.timezone("US/Eastern")
    )
    assert chain.bid[0] == Decimal("167.8")
    assert chain.bidSize[0] == 164
    assert chain.mid[0] == Decimal("168.62")
    assert chain.ask[0] == Decimal("169.45")
    assert chain.askSize[0] == 25
    assert chain.last[0] == Decimal("170.55")
    assert chain.openInterest[0] == 11
    assert chain.volume[0] == 0
    assert chain.inTheMoney[0]
    assert chain.intrinsicValue[0] == Decimal("169.2")
    assert chain.extrinsicValue[0] == Decimal("0.58")
    assert chain.underlyingPrice[0] == Decimal("279.2")
    assert chain.iv[0] == 0
    assert chain.delta[0] == 1
    assert chain.gamma[0] == 0
    assert chain.theta[0] == -0.011
    assert chain.vega[0] == 0


def test_get_options_chain_response_200_json(load_json, respx_mock, client):
    mock_data = load_json("options_chain_response_200")

    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )
    chain = client.options.chain("AAPL", output_format=OutputFormat.JSON)
    assert chain == mock_data


def test_get_options_chain_response_200_expiration_all(load_json, respx_mock, client):
    mock_data = load_json("options_chain_response_200")

    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )
    chain = client.options.chain(
        "AAPL", expiration="all", output_format=OutputFormat.JSON
    )
    assert chain == mock_data
    assert respx_mock.calls.last.request.url.params["expiration"] == "all"

    chain = client.options.chain(
        "AAPL", expiration="ALL", output_format=OutputFormat.JSON
    )
    assert chain == mock_data
    assert respx_mock.calls.last.request.url.params["expiration"] == "all"


@pytest.mark.parametrize(
    ("fixture", "date_key", "attribute", "use_human_readable"),
    [
        ("options_chain_response_200", "firstTraded", "firstTraded", False),
        ("options_chain_human_response_200", "First Traded", "First_Traded", True),
    ],
    ids=["plain", "human"],
)
def test_options_chain_keeps_a_null_date_in_its_row(
    load_json, respx_mock, client, fixture, date_key, attribute, use_human_readable
):
    """A contract with no first trade answers `null`; the model reads it as
    `None` in that contract's row and every other row keeps its date."""
    body = load_json(fixture)
    body[date_key][1] = None
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=body, status_code=200
    )

    chain = client.options.chain(
        "AAPL",
        output_format=OutputFormat.INTERNAL,
        use_human_readable=use_human_readable,
    )

    dates = getattr(chain, attribute)
    assert len(dates) == len(body[date_key])
    assert dates[1] is None
    eastern = pytz.timezone("US/Eastern")
    assert dates[0] == datetime.datetime.fromtimestamp(body[date_key][0], tz=eastern)
    assert dates[2] == datetime.datetime.fromtimestamp(body[date_key][2], tz=eastern)


def test_get_options_chain_human_response_200(load_json, respx_mock, client):
    mock_data = load_json("options_chain_human_response_200")

    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data,
        status_code=200,
    )

    chain = client.options.chain(
        "AAPL", output_format=OutputFormat.INTERNAL, use_human_readable=True
    )

    assert len(chain.Symbol) == 200
    assert chain.Symbol[0] == "AAPL251219C00005000"
    assert chain.Underlying[0] == "AAPL"
    assert chain.Expiration_Date[0] == datetime.datetime.fromtimestamp(
        1766178000, tz=pytz.timezone("US/Eastern")
    )
    assert chain.Option_Side[0] == "call"
    assert chain.Strike[0] == 5
    assert chain.First_Traded[0] == datetime.datetime.fromtimestamp(
        1721136600, tz=pytz.timezone("US/Eastern")
    )
    assert chain.Days_To_Expiration[0] == 7
    assert chain.Date[0] == datetime.datetime.fromtimestamp(
        1765556009, tz=pytz.timezone("US/Eastern")
    )
    assert chain.Bid[0] == Decimal("272.3")
    assert chain.Bid_Size[0] == 299
    assert chain.Mid[0] == Decimal("273.02")
    assert chain.Ask[0] == Decimal("273.75")
    assert chain.Ask_Size[0] == 309
    assert chain.Last[0] == Decimal("273.72")
    assert chain.Open_Interest[0] == 255
    assert chain.Volume[0] == 20
    assert chain.In_The_Money[0]
    assert chain.Intrinsic_Value[0] == Decimal("272.7")
    assert chain.Extrinsic_Value[0] == Decimal("0.32")
    assert chain.Underlying_Price[0] == Decimal("277.7")
    assert chain.IV[0] == 5.0
    assert chain.Delta[0] == 1
    assert chain.Gamma[0] == 0
    assert chain.Theta[0] == -0.0005
    assert chain.Vega[0] == 0


def test_get_options_chain_response_400(respx_mock, client):
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json={},
        status_code=400,
    )

    with pytest.raises(BadRequestError) as exc_info:
        client.options.chain(symbol="AAPL", output_format=OutputFormat.INTERNAL)
    assert_failed_answer(
        exc_info.value, 400, "https://api.marketdata.app/v1/options/chain/AAPL/", "{}"
    )


def test_get_options_chain_status_offline(load_json, respx_mock, client):
    mock_data = {
        "s": "ok",
        "service": ["/v1/options/chain/"],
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

    route = respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json={},
        status_code=501,
    )

    with pytest.raises(ServerError) as exc_info:
        client.options.chain("AAPL", output_format=OutputFormat.INTERNAL)
    assert route.call_count == 1
    assert_failed_answer(
        exc_info.value, 501, "https://api.marketdata.app/v1/options/chain/AAPL/", "{}"
    )


def test_get_options_chain_response_200_csv(respx_mock, client):
    """A CSV answer whose header names the resource's columns is written to
    the file as it came."""
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        text="optionSymbol,underlying,strike\nAAPL260116C00200000,AAPL,200\n",
        status_code=200,
    )
    output = client.options.chain(
        "AAPL", output_format=OutputFormat.CSV, filename="test.csv"
    )
    assert (
        pathlib.Path(output).read_text()
        == "optionSymbol,underlying,strike\nAAPL260116C00200000,AAPL,200\n"
    )


def test_options_chain_input_date_range_aliases_on_wire(load_json, respx_mock, client):
    mock_data = load_json("options_chain_response_200")
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data, status_code=200
    )

    client.options.chain(
        "AAPL",
        from_date="2026-04-14",
        to_date="2026-04-18",
        output_format=OutputFormat.INTERNAL,
    )

    params = respx_mock.calls.last.request.url.params
    assert params.get("from") == "2026-04-14"
    assert params.get("to") == "2026-04-18"
    assert params.get("from_date") is None
    assert params.get("to_date") is None


def test_options_chain_input_strike_limit_typed_as_int():
    """Issue #24: `strike_limit` is a count of strikes, so an integer input
    must be kept as an int instead of being coerced to a float.
    """
    input_params = OptionsChainInput(strike_limit=10)
    assert input_params.strike_limit == 10
    assert type(input_params.strike_limit) is int


def test_options_chain_strike_limit_is_int_on_wire(load_json, respx_mock, client):
    """Issue #24: `strike_limit=10` must be sent as `strikeLimit=10`, not as the
    float `strikeLimit=10.0` that the API rejects.
    """
    mock_data = load_json("options_chain_response_200")
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data, status_code=200
    )

    client.options.chain("AAPL", strike_limit=10, output_format=OutputFormat.INTERNAL)

    params = respx_mock.calls.last.request.url.params
    assert params.get("strikeLimit") == "10"


def test_options_chain_input_days_to_expiration_alias_on_wire(
    load_json, respx_mock, client
):
    mock_data = load_json("options_chain_response_200")
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data, status_code=200
    )

    client.options.chain(
        "AAPL",
        days_to_expiration=30,
        output_format=OutputFormat.INTERNAL,
    )

    params = respx_mock.calls.last.request.url.params
    assert params.get("dte") == "30"
    assert params.get("days_to_expiration") is None


CHAIN_CSV = "optionSymbol,underlying,strike\nAAPL260116C00200000,AAPL,200\n"


@pytest.mark.parametrize(
    "output_format",
    [
        OutputFormat.INTERNAL,
        OutputFormat.JSON,
        OutputFormat.CSV,
        OutputFormat.DATAFRAME,
    ],
)
@pytest.mark.parametrize(
    ("passed", "sent"),
    [
        (30, "30"),
        ("15,30,45", "15,30,45"),
        ("0-45", "0-45"),
        ("<45", "<45"),
        ("<=45", "<=45"),
        (">30", ">30"),
        (">=30", ">=30"),
    ],
    ids=[
        "single_value",
        "comma_list",
        "closed_range",
        "below",
        "at_most",
        "above",
        "at_least",
    ],
)
def test_options_chain_dte_expression_forms_on_wire(
    load_json, respx_mock, client, passed, sent, output_format
):
    """Send each `dte` form as written and read the answer in every format.

    Args:
        passed: The `days_to_expiration` value given to `options.chain`.
        sent: The `dte` value the request must carry.
        output_format: The format the call answers in.
    """
    mock_data = load_json("options_chain_response_200")
    route = respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/")
    extra = {}
    if output_format == OutputFormat.CSV:
        route.respond(text=CHAIN_CSV, status_code=200)
        extra["filename"] = "chain.csv"
    else:
        route.respond(json=mock_data, status_code=200)

    answer = client.options.chain(
        "AAPL",
        days_to_expiration=passed,
        output_format=output_format,
        **extra,
    )

    params = respx_mock.calls.last.request.url.params
    assert params.get("dte") == sent
    assert params.get("days_to_expiration") is None
    assert params.get("format") == (
        "csv" if output_format == OutputFormat.CSV else "json"
    )
    if output_format == OutputFormat.INTERNAL:
        assert isinstance(answer, OptionsChain)
        assert len(answer.optionSymbol) == 75
    elif output_format == OutputFormat.JSON:
        assert answer == mock_data
    elif output_format == OutputFormat.CSV:
        assert pathlib.Path(answer).read_text() == CHAIN_CSV
    else:
        assert len(answer) == 75


@pytest.mark.parametrize(
    "output_format",
    [
        OutputFormat.INTERNAL,
        OutputFormat.JSON,
        OutputFormat.CSV,
        OutputFormat.DATAFRAME,
    ],
)
@pytest.mark.parametrize("model", ["bsm", "bjs", "crr", "baw", "default"])
def test_options_chain_model_forms_on_wire(
    load_json, respx_mock, client, model, output_format
):
    """3.0.0: each `model` value is sent on the wire as written, in every
    output format, on a historical request (`date` required alongside it).

    Args:
        model: The `model` value given to `options.chain`.
        output_format: The format the call answers in.
    """
    mock_data = load_json("options_chain_response_200")
    route = respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/")
    extra = {}
    if output_format == OutputFormat.CSV:
        route.respond(text=CHAIN_CSV, status_code=200)
        extra["filename"] = "chain.csv"
    else:
        route.respond(json=mock_data, status_code=200)

    answer = client.options.chain(
        "AAPL",
        date="2024-12-31",
        model=model,
        output_format=output_format,
        **extra,
    )

    params = respx_mock.calls.last.request.url.params
    assert params.get("model") == model
    assert params.get("date") == "2024-12-31"
    if output_format == OutputFormat.INTERNAL:
        assert isinstance(answer, OptionsChain)
    elif output_format == OutputFormat.JSON:
        assert answer == mock_data
    elif output_format == OutputFormat.CSV:
        assert pathlib.Path(answer).read_text() == CHAIN_CSV
    else:
        assert len(answer) == 75


def test_options_chain_without_model_sends_no_model_param(
    load_json, respx_mock, client
):
    """Regression: omitting `model` must not add it to the request."""
    mock_data = load_json("options_chain_response_200")
    respx_mock.get("https://api.marketdata.app/v1/options/chain/AAPL/").respond(
        json=mock_data, status_code=200
    )

    client.options.chain("AAPL", date="2024-12-31", output_format=OutputFormat.INTERNAL)

    params = respx_mock.calls.last.request.url.params
    assert params.get("model") is None
