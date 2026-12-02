"""Errors raised by the data layer."""


class DataError(Exception):
    """Base class for data problems the user can act on."""


class NotCachedError(DataError):
    """The requested data has not been downloaded yet."""


class ProviderError(DataError):
    """An external source failed or returned something unusable."""


class NoFundamentalsError(ProviderError):
    """The SEC has no XBRL financial data for this ticker, as with most ETFs."""
