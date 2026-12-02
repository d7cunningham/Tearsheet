"""Point-in-time company financials.

Every lookup takes an `as_of` date and uses only values filed **before** that date. Filing
dates carry no time of day and many reports arrive after the market closes, so a report
filed on Tuesday is first usable on Wednesday.
"""

from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.data.concepts import (
    BALANCE_SHEET_SHARES,
    CONCEPTS,
    COVER_PAGE_SHARES,
    DILUTED_SHARES,
    SHARE_TAGS,
    Concept,
)
from tearsheet.data.errors import DataError

# A company that stops reporting an item shouldn't keep its last value for ever. An annual
# figure stays current until the next 10-K, up to about 15 months after its period ended.
MAX_AGE = timedelta(days=460)

# Fiscal years can have 52 or 53 weeks, so periods match within a tolerance.
_TOLERANCE = 10
_YEAR = range(350, 381)


@dataclass(frozen=True)
class Fact:
    """One value from one filing. `start` is None for balance sheet items."""

    start: date | None
    end: date
    value: float
    filed: date

    @property
    def days(self) -> int:
        """Length of the period in days, or 0 for an instant."""
        return (self.end - self.start).days + 1 if self.start else 0


@dataclass(frozen=True)
class Value:
    """The answer to a lookup, with the dates that justify it."""

    value: float
    period_end: date
    filed: date


class Fundamentals:
    """Financials for one company."""

    def __init__(self, facts: pd.DataFrame) -> None:
        self._facts: dict[str, list[Fact]] = {}
        expected_unit = {tag: c.unit for c in CONCEPTS.values() for tag in c.tags}
        expected_unit |= dict.fromkeys(SHARE_TAGS, "shares")
        columns = ("tag", "unit", "start", "end", "value", "filed")
        for tag, unit, start, end, value, filed in zip(
            *(facts[name].tolist() for name in columns), strict=True
        ):
            if expected_unit.get(tag) != unit:
                continue
            begins = None if pd.isna(start) else start.date()
            fact = Fact(begins, end.date(), value, filed.date())
            self._facts.setdefault(tag, []).append(fact)
        for series in self._facts.values():
            series.sort(key=lambda fact: (fact.filed, fact.end))

    def latest(self, item: str, as_of: date) -> Value | None:
        """Return the current value of `item`.

        For flow items this is the trailing twelve months. For balance sheet items it is the
        most recent balance.
        """
        concept = _concept(item)
        lookup = _trailing_year if concept.kind == "flow" else _latest_instant
        found = (lookup(self._known(tag, as_of)) for tag in concept.tags)
        return _freshest(found, as_of)

    def annual(self, item: str, as_of: date) -> list[Value]:
        """Return fiscal-year values, oldest first, as they stood on `as_of`."""
        concept = _concept(item)
        years: list[Fact] = []
        for tag in concept.tags:
            for fact in self._annual_candidates(concept.kind, tag, as_of):
                if not any(abs((fact.end - y.end).days) <= _TOLERANCE for y in years):
                    years.append(fact)
        years.sort(key=lambda fact: fact.end)
        return [Value(fact.value, fact.end, fact.filed) for fact in years]

    def _annual_candidates(self, kind: str, tag: str, as_of: date) -> list[Fact]:
        known = self._known(tag, as_of)
        if kind == "flow":
            return [fact for fact in known if fact.days in _YEAR]
        year_ends = [value.period_end for value in self.annual("net_income", as_of)]
        return [fact for fact in known if fact.start is None and fact.end in year_ends]

    def shares_outstanding(self, as_of: date, splits: Sequence[tuple[date, float]]) -> Value | None:
        """Return shares outstanding on `as_of`, in that day's share units.

        A count from before a stock split must be scaled before it is multiplied by a price
        from after it. `splits` holds (effective date, new shares per old share).

        The cover-page count is preferred. Companies with several share classes usually lack
        a single one, so balance sheet and then weighted diluted counts are fallbacks.
        """
        cover = _freshest([_latest_instant(self._known(COVER_PAGE_SHARES, as_of))], as_of)
        if cover:
            return _apply_splits(cover, cover.period_end, as_of, splits)
        # Accounting rules require these two to reflect splits up to the filing date already.
        balance = _latest_instant(self._known(BALANCE_SHEET_SHARES, as_of))
        diluted = _latest_period(self._known(DILUTED_SHARES, as_of))
        value = _freshest([balance, diluted], as_of)
        return _apply_splits(value, value.filed, as_of, splits) if value else None

    def daily(
        self, item: str, dates: Sequence[date], splits: Sequence[tuple[date, float]] = ()
    ) -> npt.NDArray[np.float64]:
        """Return the point-in-time value for each of `dates` (ascending), NaN if unknown.

        Equivalent to calling `latest` for every date, but only recomputed after a filing.
        """
        shares = item == "shares_outstanding"
        tags = SHARE_TAGS if shares else _concept(item).tags
        changes = {fact.filed for tag in tags for fact in self._facts.get(tag, [])}
        if shares:
            changes |= {day - timedelta(days=1) for day, _ in splits}
        breakpoints = sorted(changes)

        result = np.full(len(dates), np.nan)
        current: Value | None = None
        previous_block = -1
        for i, day in enumerate(dates):
            block = bisect_left(breakpoints, day)  # Number of changes strictly before `day`.
            if block != previous_block:
                current = self.shares_outstanding(day, splits) if shares else self.latest(item, day)
                previous_block = block
            if current and day - current.period_end <= MAX_AGE:
                result[i] = current.value
        return result

    def _known(self, tag: str, as_of: date) -> list[Fact]:
        """Return the latest version of each period filed before `as_of`."""
        series = self._facts.get(tag, [])
        visible = series[: bisect_left(series, as_of, key=lambda fact: fact.filed)]
        return list({(fact.start, fact.end): fact for fact in visible}.values())


def _concept(item: str) -> Concept:
    try:
        return CONCEPTS[item]
    except KeyError:
        raise DataError(f"Unknown item {item!r}. Available: {', '.join(CONCEPTS)}") from None


def _trailing_year(known: list[Fact]) -> Value | None:
    """Last fiscal year + this year to date - the same part of last year.

    Cash flow statements in 10-Qs only report year-to-date figures, so summing four quarters
    isn't possible in general. This form works for every flow item.
    """
    annual = max((f for f in known if f.days in _YEAR), key=lambda f: f.end, default=None)
    if annual is None or annual.start is None:
        return None
    full_year = Value(annual.value, annual.end, annual.filed)

    next_start = annual.end + timedelta(days=1)
    to_date = max(
        (f for f in known if f.end > annual.end and _near(f.start, next_start)),
        key=lambda f: f.end,
        default=None,
    )
    if to_date is None:
        return full_year
    prior = min(
        (
            f
            for f in known
            if _near(f.start, annual.start) and abs(f.days - to_date.days) <= _TOLERANCE
        ),
        key=lambda f: abs(f.days - to_date.days),
        default=None,
    )
    if prior is None:
        return full_year
    filed = max(annual.filed, to_date.filed, prior.filed)
    return Value(annual.value + to_date.value - prior.value, to_date.end, filed)


def _near(day: date | None, target: date) -> bool:
    return day is not None and abs((day - target).days) <= _TOLERANCE


def _latest_instant(known: list[Fact]) -> Value | None:
    return _latest_period([fact for fact in known if fact.start is None])


def _latest_period(known: list[Fact]) -> Value | None:
    # For equal end dates prefer the shortest period: it is the most recent average.
    fact = max(known, key=lambda f: (f.end, -f.days), default=None)
    return Value(fact.value, fact.end, fact.filed) if fact else None


def _freshest(values: Iterable[Value | None], as_of: date) -> Value | None:
    """Return the value with the latest period, preferring earlier entries on ties."""
    current = [v for v in values if v and as_of - v.period_end <= MAX_AGE]
    return max(current, key=lambda v: v.period_end, default=None)


def _apply_splits(
    value: Value, counted_on: date, as_of: date, splits: Sequence[tuple[date, float]]
) -> Value:
    factor = 1.0
    for day, ratio in splits:
        if counted_on < day <= as_of:
            factor *= ratio
    return Value(value.value * factor, value.period_end, value.filed)
