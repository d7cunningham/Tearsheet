"""Ticker normalisation."""

import re

from tearsheet.data.errors import DataError

_VALID = re.compile(r"\^?[A-Z0-9]+(-[A-Z0-9]+)*")


def normalise_ticker(ticker: str) -> str:
    """Return the canonical form of a ticker, such as `BRK-B` for `brk.b`.

    Tickers become file names, so anything unexpected is rejected.
    """
    canonical = ticker.strip().upper().replace(".", "-")
    if len(canonical) > 12 or not _VALID.fullmatch(canonical):
        raise DataError(f"Invalid ticker: {ticker!r}")
    return canonical
