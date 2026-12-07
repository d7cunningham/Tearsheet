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
from tearsheet.data.membership import MEMBERS, members_on
from tearsheet.data.tickers import normalise_ticker
from tearsheet.engine.market import MARKET_FIELDS, Market

SHARES = "shares_outstanding"
MARKET_CAP = "market_cap"
MEMBER = "sp500_member"
"""1 on days a ticker was in the S&P 500 and 0 on others, from Wikipedia's list of changes."""
_UPDATE_GAP = pd.Timedelta(days=14)

ITEMS = (*CONCEPTS, SHARES, MARKET_CAP, MEMBER)

INDEX = "sp500"
"""A universe entry that stands for every company in the S&P 500 at some time in the backtest."""
_COVERED = 0.9
_NO_MEMBERS = "The S&P 500's past members aren't downloaded. Run: tearsheet members update"


def expand_universe(
    cache: Cache,
    universe: Sequence[str],
    fundamentals: Sequence[str],
    start: date | None,
    end: date | None,
) -> tuple[list[str], list[str], date | None, list[str]]:
    """Replace `"sp500"` in a universe with the index's members, and add `sp500_member`.

    Returns the tickers, the fundamentals, the start date and notes. Current members without
    data are reported as missing, so that they can be downloaded. Past members without it are left
    out with a note, because free data lacks most delisted companies. Without a start date,
    trading starts on the first day that nine in ten of that day's members have prices.
    """
    if INDEX not in universe:
        return list(universe), list(fundamentals), start, []
    if not cache.has_frame(MEMBERS):
        raise DataError(_NO_MEMBERS)
    members = cache.read_frame(MEMBERS)
    if end is not None:
        members = members[members["start"] <= pd.Timestamp(end)]
    if start is not None:
        members = members[~(members["end"] <= pd.Timestamp(start))]
    firsts = cache.price_summary().set_index("ticker")["first"]
    financial = any(item != MEMBER for item in fundamentals)

    def stored(ticker: str) -> bool:
        if ticker not in firsts.index:
            return False
        if not financial or ticker in cache.read_without_financials():
            return True
        cik = cache.read_companies().get(ticker)
        return cik is not None and cache.has_facts(cik)

    current = members.loc[members["end"].isna(), "ticker"]
    missing = [ticker for ticker in current if not stored(ticker)]
    if missing:
        raise NotCachedError(
            f"No cached data for {len(missing)} current S&P 500 members. "
            f"Run: tearsheet data update {' '.join(missing)}",
            missing,
        )
    tickers = [ticker for ticker in dict.fromkeys(members["ticker"]) if stored(ticker)]
    notes = []
    if lost := members["ticker"].nunique() - len(tickers):
        lacking = "prices or financials" if financial else "prices"
        notes.append(
            f"{lost} past S&P 500 members have no {lacking}, as free data lacks most delisted "
            f"companies. They are left out, so the result is somewhat too good."
        )
    if financial:
        # A company only counts once its financials are filed too. Most companies' machine-
        # readable filings begin between 2009 and 2011. Only members with data count here, or
        # the missing delisted companies would hold the start back for years.
        companies, filed = cache.read_companies(), cache.first_filings()
        without = cache.read_without_financials()
        begins = pd.Series(
            {
                t: firsts[t] if t in without else max(firsts[t], filed.get(companies[t], firsts[t]))
                for t in tickers
            }
        )
        earliest = _covered_from(members[members["ticker"].isin(tickers)], begins, end)
        if start is not None and start < earliest:
            notes.append(
                f"Trading starts on {earliest:%-d %b %Y} instead, when most members' SEC "
                f"financials begin."
            )
        start = max(start or earliest, earliest)
    elif start is None:
        start = _covered_from(members, firsts, end)
    others = [ticker for ticker in universe if ticker != INDEX and ticker not in tickers]
    items = list(dict.fromkeys([*fundamentals, MEMBER]))
    return [*others, *tickers], items, start, notes


def _covered_from(members: pd.DataFrame, firsts: pd.Series, end: date | None) -> date:
    """Return the first month start on which most of that day's members have begun.

    `firsts` gives the day each ticker begins.
    """
    for day in pd.date_range(members["start"].min(), end or firsts.max(), freq="MS"):
        tickers = members_on(members, day.date())["ticker"]
        known = firsts.reindex(tickers)
        if len(tickers) and (known <= day).mean() >= _COVERED:
            return day.date()
    raise DataError("Too few S&P 500 members have prices. Run: tearsheet data update")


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
        raise DataError(_NO_MEMBERS)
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
