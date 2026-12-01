import datetime
from typing import Annotated, Any

from marketdata.api_error import api_error_handler
from marketdata.docs import docs
from marketdata.input_types.base import OutputFormat, UserUniversalAPIParams
from marketdata.input_types.stocks import StocksEarningsInput
from marketdata.internal_settings import _DEFAULT_TIMEZONE
from marketdata.output_handlers import get_dataframe_output_handler
from marketdata.output_types.stocks_earnings import (
    StockEarnings,
    StockEarningsHumanReadable,
)
from marketdata.params import universal_params
from marketdata.resources.base import (
    BaseResource,
    _check_csv_header,
    _parse_json_object,
    model_errors,
    no_data_result,
)
from marketdata.utils import encode_path_segment, is_no_data


def _anchor_countback(input_params: StocksEarningsInput) -> StocksEarningsInput:
    """Set `to_date` to today, in US/Eastern, when `countback` is the only bound.

    Args:
        input_params: The validated input of the call.

    Returns:
        A copy with `to_date` set when the input has `countback` and none of
        `from_date`, `to_date` or `date`; the input itself otherwise.
    """
    bounds = (input_params.from_date, input_params.to_date, input_params.date)
    if input_params.countback is None or any(b is not None for b in bounds):
        return input_params
    # Without a bound the API counts back from its default end, 3 years ahead.
    today = datetime.datetime.now(_DEFAULT_TIMEZONE).date()
    return input_params.model_copy(update={"to_date": today})


@api_error_handler(service="/v1/stocks/earnings/")
@docs(exclude_params=["user_universal_params", "input_params"])
@universal_params(resource_input_type=StocksEarningsInput)
def earnings(
    self: BaseResource,
    symbol: Annotated[str, "The symbol to fetch earnings for"],
    *,
    user_universal_params: UserUniversalAPIParams,
    input_params: StocksEarningsInput,
    **kwargs: dict[str, Any],
) -> StockEarnings | StockEarningsHumanReadable | dict | str:
    """
    Fetches stock earnings data for a symbol.
    """
    user_universal_params = self._validate_user_universal_params(
        self.client.default_params, user_universal_params
    )

    url = self._build_url(
        path=f"stocks/earnings/{encode_path_segment(symbol)}/",
        user_universal_params=user_universal_params,
        input_params=_anchor_countback(input_params),
        extra_params=kwargs,
        excluded_params=["symbol"],
    )

    self.logger.debug("Fetching stock earnings...")

    response = self.client._make_request(method="GET", url=url)

    output_model = (
        StockEarningsHumanReadable
        if user_universal_params.use_human_readable
        else StockEarnings
    )

    if is_no_data(response):
        return no_data_result(
            user_universal_params,
            output_model,
            as_records=False,
            index_columns=["symbol", "Symbol"],
            response=response,
        )

    if user_universal_params.output_format == OutputFormat.DATAFRAME:
        data = _parse_json_object(response, output_model)
        handler = get_dataframe_output_handler()
        return handler(data, output_model, user_universal_params).get_result(
            index_columns=["symbol", "Symbol"]
        )

    elif user_universal_params.output_format == OutputFormat.INTERNAL:
        data = _parse_json_object(response, output_model, exact=True)
        with model_errors(response):
            return output_model.from_dict(data)

    elif user_universal_params.output_format == OutputFormat.JSON:
        return _parse_json_object(response, output_model)

    elif user_universal_params.output_format == OutputFormat.CSV:
        _check_csv_header(
            response,
            output_model,
            with_header=user_universal_params.add_headers is not False,
        )
        return user_universal_params.write_file(response.text)

    # This line should never be reached due to the universal_params decorator validating the output format
    # but we add it to satisfy the type checker and avoid coverage errors.
    raise ValueError(
        f"Invalid output format: {user_universal_params.output_format}"
    )  # pragma: no cover
