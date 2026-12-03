"""Errors raised by the data layer."""

from collections.abc import Sequence


class DataError(Exception):
    """Base class for data problems the user can act on."""


class NotCachedError(DataError):
    """The requested data has not been downloaded yet. `tickers` lists what is missing."""

    def __init__(self, message: str, tickers: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.tickers = tuple(tickers)


class ProviderError(DataError):
    """An external source failed or returned something unusable."""


class NoFundamentalsError(ProviderError):
    """The SEC has no XBRL financial data for this ticker, as with most ETFs."""


class NotFoundError(ProviderError):
    """The source has nothing at this address."""
