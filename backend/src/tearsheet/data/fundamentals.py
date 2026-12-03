"""Point-in-time company financials.

Every lookup takes an `as_of` date and uses only values filed **before** that date. Filing
dates carry no time of day and many reports arrive after the market closes, so a report
filed on Tuesday is first usable on Wednesday.
"""

from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.data.concepts import (
    BALANCE_SHEET_SHARES,
    CONCEPTS,
    COVER_PAGE_SHARES,
    DILUTED_SHARES,
    SALES_WITH_TAXES,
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
_SAME_PERIOD = 20
_LEAST_OF_TOTAL = 0.5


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
        self._drop_partial_sales()

    def _drop_partial_sales(self) -> None:
        """Forget revenue that can only be part of the total.

        Some companies also file the sales of a joint venture or a division under the general tag,
        as General Mills did. It shows because the same report has far more for the same period
        under another tag.
        """
        tags = [tag for tag in CONCEPTS["revenue"].tags if tag != SALES_WITH_TAXES]
        most: dict[tuple[date | None, date, date], float] = {}
        for tag in tags:
            for fact in self._facts.get(tag, []):
                key = (fact.start, fact.end, fact.filed)
                most[key] = max(fact.value, most.get(key, fact.value))
        for tag in tags:
            if tag in self._facts:
                self._facts[tag] = [
                    fact
                    for fact in self._facts[tag]
                    if fact.value >= _LEAST_OF_TOTAL * most[fact.start, fact.end, fact.filed]
                    or fact.value == most[fact.start, fact.end, fact.filed]
                ]

    def latest(self, item: str, as_of: date) -> Value | None:
        """Return the current value of `item`.

        For flow items this is the trailing twelve months. For balance sheet items it is the
        most recent balance.
        """
        concept = _concept(item)
        lookup = _trailing_year if concept.kind == "flow" else _latest_instant
        found = (lookup(self._known(tag, as_of)) for tag in concept.tags)
        return _freshest(found, as_of)

    def filing_dates(self) -> list[date]:
        """Return every day on which something was filed, in order."""
        return sorted({fact.filed for series in self._facts.values() for fact in series})

    def earlier(self, item: str, as_of: date, years: int = 1) -> Value | None:
        """Return the value of `item` a number of years before the current one.

        It covers the same part of the fiscal year, as it was known on `as_of`.
        """
        current = self.latest(item, as_of)
        if current is None:
            return None
        target = current.period_end - timedelta(days=round(365.25 * years))
        concept = _concept(item)
        lookup = _trailing_year if concept.kind == "flow" else _latest_instant
        limit = target + timedelta(days=_SAME_PERIOD)
        for tag in concept.tags:
            found = lookup([fact for fact in self._known(tag, as_of) if fact.end <= limit])
            if found and abs((found.period_end - target).days) <= _SAME_PERIOD:
                return found
        return None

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

        Filings contain typing errors: Oracle once reported 4.8 quadrillion shares. So a count
        is only used if a second source roughly agrees, when there is one. The cover page is
        preferred. Companies with several share classes usually lack a single cover count, and
        the balance sheet or diluted average steps in.
        """
        covers = sorted(self._known(COVER_PAGE_SHARES, as_of), key=lambda fact: fact.end)
        balance = _latest_instant(self._known(BALANCE_SHEET_SHARES, as_of))
        diluted = _latest_period(self._known(DILUTED_SHARES, as_of))
        others = sorted((v for v in (balance, diluted) if v), key=lambda v: v.period_end)
        ranked = [_latest_period(covers[-1:]), *reversed(others), _latest_period(covers[-2:-1])]
        # Reports filed after a split use the new share count, even for earlier dates.
        counts = [
            _apply_splits(value, as_of, splits)
            for value in ranked
            if value and value.value > 0 and as_of - value.period_end <= MAX_AGE
        ]
        if len(counts) == 1:
            return counts[0]
        return next(
            (c for c in counts if any(_agree(c, other) for other in counts if other is not c)), None
        )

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


def _agree(a: Value, b: Value) -> bool:
    """Whether two share counts are close enough. Mergers can raise one by over half."""
    return max(a.value, b.value) <= 1.8 * min(a.value, b.value)


def _apply_splits(value: Value, as_of: date, splits: Sequence[tuple[date, float]]) -> Value:
    factor = 1.0
    for day, ratio in splits:
        if value.filed < day <= as_of and _is_share_split(ratio):
            factor *= ratio
    return Value(value.value * factor, value.period_end, value.filed)


def _is_share_split(ratio: float) -> bool:
    """Whether a price adjustment was a real split, such as 4-for-1 or 3-for-2.

    Yahoo also records spin-offs as splits, with ratios like 2.0842. Those change the price
    but not the number of shares.
    """
    return abs(ratio - float(Fraction(ratio).limit_denominator(20))) < 1e-4 * ratio
