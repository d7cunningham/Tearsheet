"""Download data into the local cache."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError, NoFundamentalsError
from tearsheet.data.factors import fetch_factors
from tearsheet.data.prices import PriceProvider, clean_prices
from tearsheet.data.successions import PREDECESSORS, join_histories
from tearsheet.data.tickers import normalise_ticker


@dataclass(frozen=True)
class Update:
    """The outcome for one ticker and one kind of data."""

    ticker: str
    kind: str
    ok: bool
    message: str


def update_prices(cache: Cache, provider: PriceProvider, tickers: Sequence[str]) -> list[Update]:
    """Refresh prices. A failure for one ticker doesn't stop the others."""
    results = []
    for raw in tickers:
        try:
            ticker = normalise_ticker(raw)
            prices = clean_prices(provider.fetch(ticker), ticker, datetime.now(UTC))
            cache.write_prices(ticker, prices)
            first, last = prices["date"].iloc[0].date(), prices["date"].iloc[-1].date()
            message = f"{len(prices):,} days, {first} to {last}"
            results.append(Update(ticker, "prices", True, message))
        except DataError as error:
            results.append(Update(raw, "prices", False, str(error)))
    return results


def update_fundamentals(cache: Cache, client: EdgarClient, tickers: Sequence[str]) -> list[Update]:
    """Refresh SEC financials. A failure for one ticker doesn't stop the others."""
    # Keep companies that have since left the SEC's current list.
    companies = cache.read_companies() | client.companies()
    cache.write_companies(companies)
    without = cache.read_without_financials()
    results = []
    for raw in tickers:
        try:
            ticker = normalise_ticker(raw)
            if ticker not in companies:
                raise NoFundamentalsError("The SEC doesn't list this ticker")
            cik = companies[ticker]
            facts = join_histories(
                [client.facts(number) for number in (cik, *PREDECESSORS.get(cik, ()))]
            )
            cache.write_facts(cik, facts)
            without.discard(ticker)
            message = f"{len(facts):,} values, latest filed {facts['filed'].max().date()}"
            if _looks_incomplete(cache, ticker, facts):
                message += (
                    f". WARNING: filings only start {facts['filed'].min().date()}, long after "
                    f"its prices. Earlier ones may be under an old company number"
                )
            results.append(Update(ticker, "financials", True, message))
        except NoFundamentalsError as error:
            without.add(ticker)
            results.append(Update(raw, "financials", True, f"none ({error}). Normal for ETFs."))
        except DataError as error:
            results.append(Update(raw, "financials", False, str(error)))
    cache.write_without_financials(without)
    return results


def update_factors(cache: Cache) -> Update:
    """Refresh the factor returns used for attribution and the risk-free rate."""
    try:
        factors = fetch_factors()
    except DataError as error:
        return Update("-", "factors", False, str(error))
    cache.write_factors(factors)
    return Update("-", "factors", True, f"up to {factors['date'].iloc[-1].date()}")


def _looks_incomplete(cache: Cache, ticker: str, facts: pd.DataFrame) -> bool:
    """Whether filings start years after they should, as after an unlisted reorganisation."""
    if not cache.has_prices(ticker):
        return False
    listed = cache.read_prices([ticker])["date"].iloc[0]
    expected = max(listed, _XBRL_REQUIRED)
    return bool(facts["filed"].min() > expected + pd.DateOffset(years=2))


# Smaller companies were the last to start filing XBRL, for periods after 15 June 2011.
_XBRL_REQUIRED = pd.Timestamp("2011-06-15")
