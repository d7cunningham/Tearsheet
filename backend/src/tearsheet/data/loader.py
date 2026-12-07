"""Assemble engine markets from the local cache. Never touches the network."""

from collections.abc import Sequence
from datetime import date

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.concepts import ALL_TAGS, CONCEPTS
from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.data.factors import risk_free_rate
from tearsheet.data.fundamentals import Fundamentals
from tearsheet.data.membership import MEMBERS
from tearsheet.data.tickers import normalise_ticker
from tearsheet.engine.market import MARKET_FIELDS, Market

SHARES = "shares_outstanding"
MARKET_CAP = "market_cap"
MEMBER = "sp500_member"
"""1 on days a ticker was in the S&P 500 and 0 on others, from Wikipedia's list of changes."""
_UPDATE_GAP = pd.Timedelta(days=14)

ITEMS = (*CONCEPTS, SHARES, MARKET_CAP, MEMBER)


def load_fundamentals(cache: Cache, ticker: str, cik: int | None = None) -> Fundamentals:
    """Return cached financials for one company, by its SEC number if that is known.

    A ticker the SEC was found to have none for, such as an ETF, gets empty ones.
    """
    if ticker in cache.read_without_financials():
        return Fundamentals(pd.DataFrame(columns=["tag", "unit", "start", "end", "value", "filed"]))
    if cik is None:
        cik = cache.read_companies().get(ticker)
    if cik is None or not cache.has_facts(cik):
        raise NotCachedError(
            f"No cached SEC financials for {ticker}. Run: tearsheet data update {ticker}",
            [ticker],
        )
    return Fundamentals(cache.read_facts(cik, ALL_TAGS))


def load_splits(cache: Cache, ticker: str) -> list[tuple[date, float]]:
    """Return a ticker's splits as (effective date, new shares per old share)."""
    prices = cache.read_prices([ticker])
    splits = prices[prices["split"] != 1.0]
    return [
        (day.date(), float(ratio))
        for day, ratio in zip(splits["date"], splits["split"], strict=True)
    ]


def load_market(
    cache: Cache,
    tickers: Sequence[str],
    start: date | None = None,
    end: date | None = None,
    warmup: int = 0,
    fundamentals: Sequence[str] = (),
    since: date | None = None,
    align: bool = True,
) -> Market:
    """Build a market from cached data.

    Trading starts at the first bar on or after `start` that has `warmup` bars before it.
    Without a `start`, it begins once every ticker has that much history, and has reported any
    requested fundamentals.

    If some tickers were updated a few days later than others, all of them end on the last day
    they share. Otherwise the older ones would look as if they had been delisted. Without `align`
    they are treated that way, which suits a universe where some really were.

    `since` leaves out older prices from the start, which saves time with hundreds of tickers.
    """
    names = [normalise_ticker(ticker) for ticker in tickers]
    if len(set(names)) != len(names):
        raise DataError("The universe contains duplicate tickers")
    unknown = [item for item in fundamentals if item not in ITEMS]
    if unknown:
        raise DataError(f"Unknown fundamentals: {unknown}. Available: {', '.join(ITEMS)}")

    prices = cache.read_prices(names, since)
    if end is not None:
        prices = prices[prices["date"] <= pd.Timestamp(end)]
    if prices.empty:
        raise DataError("There are no cached prices before the end date")
    ends = prices.groupby("ticker")["date"].max()
    recent = ends[ends >= ends.max() - _UPDATE_GAP]
    if align:
        prices = prices[prices["date"] <= recent.min()]
    dates = pd.DatetimeIndex(prices["date"].unique()).sort_values()

    if start is None:
        begins = prices.groupby("ticker")["date"].min()
        if len(begins) < len(names):
            raise DataError("Some tickers have no prices before the end date")
        first = int(dates.searchsorted(begins.max())) + warmup
    else:
        first = max(int(dates.searchsorted(pd.Timestamp(start))), warmup)
    if first >= len(dates):
        raise DataError("There isn't enough price history for that start date and warmup")

    dates = dates[first - warmup :]
    matrices: dict[str, npt.NDArray[np.float64]] = {}
    for field in MARKET_FIELDS:
        wide = prices.pivot(index="date", columns="ticker", values=field)
        wide = wide.reindex(index=dates, columns=names)
        empty = {"split": 1.0, "dividend": 0.0}.get(field)
        matrices[field] = np.array(
            wide if empty is None else wide.fillna(empty), dtype=np.float64, order="C"
        )

    days = [day.date() for day in dates]
    extra = {item: np.full((len(dates), len(names)), np.nan) for item in fundamentals}
    if MEMBER in fundamentals:
        extra[MEMBER] = _membership(cache, names, dates)
    financial = [item for item in fundamentals if item != MEMBER]
    if financial:
        for column, name in enumerate(names):
            company, splits = load_fundamentals(cache, name), load_splits(cache, name)
            for item in financial:
                source = SHARES if item == MARKET_CAP else item
                values = company.daily(source, days, splits)
                if item == MARKET_CAP:
                    values = values * matrices["close"][:, column]
                extra[item][:, column] = values

    if start is None and financial:
        reported = np.concatenate([np.isfinite(extra[item]) for item in financial], axis=1)
        reported = reported[:, reported.any(axis=0)]  # Ignore what is never available.
        skip = max(0, int(reported.argmax(axis=0).max(initial=0)) - warmup)
        dates = dates[skip:]
        matrices = {name: values[skip:] for name, values in matrices.items()}
        extra = {name: values[skip:] for name, values in extra.items()}

    return Market(
        dates=dates.to_numpy().astype("datetime64[D]"),
        tickers=tuple(names),
        extra=extra,
        cash_rate=risk_free_rate(cache.read_factors(), dates).to_numpy(),
        first_bar=warmup,
        **matrices,
    )


def _membership(
    cache: Cache, names: Sequence[str], dates: pd.DatetimeIndex
) -> npt.NDArray[np.float64]:
    """Mark the days on which each ticker was in the S&P 500."""
    if not cache.has_frame(MEMBERS):
        raise DataError("The S&P 500's past members aren't downloaded. Run: tearsheet score update")
    members = cache.read_frame(MEMBERS)
    flags = np.zeros((len(dates), len(names)))
    column = {name: i for i, name in enumerate(names)}
    for ticker, start, end in zip(members["ticker"], members["start"], members["end"], strict=True):
        if ticker in column:
            during = dates >= start
            if not pd.isna(end):
                during &= dates < end
            flags[during, column[ticker]] = 1.0
    return flags
