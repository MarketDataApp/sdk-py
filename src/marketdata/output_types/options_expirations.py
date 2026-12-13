import datetime
from dataclasses import dataclass
from typing import ClassVar

from marketdata.utils import format_timestamp


def _format_expirations(expirations: list[datetime.datetime | None]) -> str:
    lines = "\n".join(
        "None" if expiration is None else expiration.strftime("%Y-%m-%d")
        for expiration in expirations
    )
    return f"Expirations:\n{lines}\n"


@dataclass
class OptionsExpirations:
    s: str
    expirations: list[datetime.datetime | None]
    updated: datetime.datetime | None = None

    def __post_init__(self):
        """Read the dates; a null date stays ``None``."""
        if self.updated is not None:
            self.updated = format_timestamp(self.updated)
        self.expirations = [
            None if expiration is None else format_timestamp(expiration)
            for expiration in self.expirations
        ]

    def __repr__(self) -> str:
        return _format_expirations(self.expirations)

    def __str__(self) -> str:
        return self.__repr__()


@dataclass
class OptionsExpirationsHumanReadable:
    api_model: ClassVar[type] = OptionsExpirations

    Expirations: list[datetime.datetime | None]
    Date: datetime.datetime | None

    def __post_init__(self):
        """Read the dates; a null date stays ``None``."""
        self.Expirations = [
            None if expiration is None else format_timestamp(expiration)
            for expiration in self.Expirations
        ]
        self.Date = None if self.Date is None else format_timestamp(self.Date)

    def __repr__(self) -> str:
        return _format_expirations(self.Expirations)

    def __str__(self) -> str:
        return self.__repr__()
