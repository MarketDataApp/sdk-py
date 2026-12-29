import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar

from marketdata.output_types.columns import _split_fields, _with_extra
from marketdata.output_types.money import coerce_numbers
from marketdata.utils import format_timestamp


@dataclass
class StockQuote:
    api_names: ClassVar[dict[str, str]] = {
        "fiftyTwoWeekHigh": "52weekHigh",
        "fiftyTwoWeekLow": "52weekLow",
    }
    # The fields the API sends only when the request sets ``use_52_week``.
    fifty_two_week_fields: ClassVar[tuple[str, ...]] = (
        "fiftyTwoWeekHigh",
        "fiftyTwoWeekLow",
    )

    symbol: str
    ask: Decimal | None
    askSize: int | None
    bid: Decimal | None
    bidSize: int | None
    mid: Decimal | None
    last: Decimal | None
    change: Decimal | None
    changepct: float | None
    volume: int | None
    updated: datetime.datetime | None
    fiftyTwoWeekHigh: Decimal | None = None
    fiftyTwoWeekLow: Decimal | None = None

    def __post_init__(self):
        """Give the numbers their annotated types and read the dates; a null date stays ``None``."""
        coerce_numbers(self)
        self.updated = None if self.updated is None else format_timestamp(self.updated)

    @property
    def change_percent(self) -> float | None:
        return self.changepct

    def __repr__(self) -> str:
        result = "Stock Quote:\n"
        result += f"Symbol: {self.symbol}\n"
        result += f"Ask: {self.ask}\n"
        result += f"Ask Size: {self.askSize}\n"
        result += f"Bid: {self.bid}\n"
        result += f"Bid Size: {self.bidSize}\n"
        result += f"Mid: {self.mid}\n"
        result += f"Last: {self.last}\n"
        return result

    def __str__(self) -> str:
        return self.__repr__()

    @classmethod
    def from_dict(cls, data: dict) -> "StockQuote":
        """Build the model from an API answer keyed by column name.

        Args:
            data: One quote, keyed as the API names its columns.

        Returns:
            The quote. A column the model does not declare is kept for ``get_extra``.

        Raises:
            TypeError: If a field is missing or a number field holds something
                that is not a number.
            ValueError: If a value cannot be read as its field's type.
        """
        fields, extra = _split_fields(cls, data)
        return _with_extra(cls(**fields), extra)


@dataclass
class StockQuotesHumanReadable:
    api_model: ClassVar[type] = StockQuote
    api_names: ClassVar[dict[str, str]] = {
        "Change_Price": "Change $",
        "Change_Percent": "Change %",
        "Fifty_Two_Week_High": "52 Week High",
        "Fifty_Two_Week_Low": "52 Week Low",
    }
    # The fields the API sends only when the request sets ``use_52_week``.
    fifty_two_week_fields: ClassVar[tuple[str, ...]] = (
        "Fifty_Two_Week_High",
        "Fifty_Two_Week_Low",
    )

    Symbol: str
    Ask: Decimal | None
    Ask_Size: int | None
    Bid: Decimal | None
    Bid_Size: int | None
    Mid: Decimal | None
    Last: Decimal | None
    Change_Price: Decimal | None
    Change_Percent: float | None
    Volume: int | None
    Date: datetime.datetime | None
    Fifty_Two_Week_High: Decimal | None = None
    Fifty_Two_Week_Low: Decimal | None = None

    def __post_init__(self):
        """Give the numbers their annotated types and read the dates; a null date stays ``None``."""
        coerce_numbers(self)
        self.Date = None if self.Date is None else format_timestamp(self.Date)

    def __repr__(self) -> str:
        result = "Stock Quote:\n"
        result += f"Symbol: {self.Symbol}\n"
        result += f"Ask: {self.Ask}\n"
        result += f"Ask Size: {self.Ask_Size}\n"
        result += f"Bid: {self.Bid}\n"
        result += f"Bid Size: {self.Bid_Size}\n"
        result += f"Mid: {self.Mid}\n"
        result += f"Last: {self.Last}\n"
        result += f"Change Price: {self.Change_Price}\n"
        result += f"Change Percent: {self.Change_Percent}\n"
        result += f"Volume: {self.Volume}\n"
        result += f"Date: {self.Date.isoformat()}\n"
        return result

    def __str__(self) -> str:
        return self.__repr__()

    @classmethod
    def from_dict(cls, data: dict) -> "StockQuotesHumanReadable":
        """Build the model from an API answer keyed by column name.

        Args:
            data: One quote, keyed as the API names its
                human-readable columns.

        Returns:
            The quote. A column the model does not declare is
            kept for ``get_extra``.

        Raises:
            TypeError: If a field is missing or a number field holds something
                that is not a number.
            ValueError: If a value cannot be read as its field's type.
        """
        fields, extra = _split_fields(cls, data)
        return _with_extra(cls(**fields), extra)
