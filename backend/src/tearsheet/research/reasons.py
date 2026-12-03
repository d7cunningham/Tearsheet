"""Reasons for and against a company, written from templates and its own figures.

They explain the rating and say how the company compares. They never say what to do.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from itertools import pairwise

from tearsheet.data.fundamentals import Fundamentals, Value
from tearsheet.research.financials import Year, add_up_debt, ratio
from tearsheet.research.quality import Check
from tearsheet.research.score import BY_NAME, Measure

STRONG, WEAK = 80.0, 20.0
_MOST = 5
_PER_COMPONENT = 2
_YEARS = 3


def explain(
    values: Mapping[str, float | None],
    percentiles: Mapping[str, float | None],
    medians: Mapping[str, float | None],
    years: Sequence[Year],
    debt_shares: Sequence[float | None],
    checks: Sequence[Check],
) -> tuple[list[str], list[str]]:
    """Return what speaks for and against the company, most striking first.

    `medians` are the middle values of the companies it was ranked with.
    """
    ranked = sorted(
        (
            (place, BY_NAME[name], value)
            for name, place in percentiles.items()
            if place is not None and (value := values.get(name)) is not None
        ),
        key=lambda item: item[0],
    )
    good = _pick([item for item in reversed(ranked) if item[0] >= STRONG], medians)
    bad = _pick([item for item in ranked if item[0] <= WEAK], medians)
    good += _margins(years, rising=True)
    bad += _margins(years, rising=False)

    if _moves(debt_shares, up=True):
        bad.append(
            f"Debt to assets has risen {_YEARS} years in a row, from {debt_shares[0]:.0%} to "
            f"{debt_shares[-1]:.0%}."
        )
    elif _moves(debt_shares, up=False):
        good.append(
            f"Debt to assets has fallen {_YEARS} years in a row, from {debt_shares[0]:.0%} to "
            f"{debt_shares[-1]:.0%}."
        )
    flags = [check.name.lower() for check in checks if check.status == "flag"]
    if flags:
        bad.append(f"Flagged by the earnings quality checks: {', '.join(flags)}.")
    return good, bad


def debt_history(company: Fundamentals, as_of: date) -> list[float | None]:
    """Return debt to assets now and in the years before, oldest first."""

    def share(years: int) -> float | None:
        def lookup(item: str) -> Value | None:
            return company.earlier(item, as_of, years) if years else company.latest(item, as_of)

        assets, debt = lookup("total_assets"), add_up_debt(lookup)
        return ratio(debt, assets.value) if assets and debt else None

    return [share(years) for years in range(_YEARS, -1, -1)]


def _pick(
    items: Sequence[tuple[float, Measure, float]], medians: Mapping[str, float | None]
) -> list[str]:
    """Write up the most extreme measures, without dwelling on one component."""
    used: dict[str, int] = {}
    texts: list[str] = []
    for _, measure, value in items:
        if used.get(measure.component, 0) == _PER_COMPONENT or len(texts) == _MOST:
            continue
        used[measure.component] = used.get(measure.component, 0) + 1
        middle = medians.get(measure.name)
        rest = "" if middle is None else f", against a peer median of {show(measure, middle)}"
        texts.append(f"{measure.label} of {show(measure, value)}{rest}.")
    return texts


def show(measure: Measure, value: float) -> str:
    """Format a measure's value."""
    if measure.format == "times":
        text = f"{value:z.1f}x"
    elif measure.format == "number":
        text = f"{value:z.1f}"
    elif measure.format == "points":
        text = f"{100 * value:+z.1f} points"
    else:
        signed = measure.name.endswith("_change") or "growth" in measure.name
        text = f"{value:+z.1%}" if signed else f"{value:z.1%}"
    return _typeset(text)


def _typeset(number: str) -> str:
    return number.replace("-", "\N{MINUS SIGN}")


def _margins(years: Sequence[Year], *, rising: bool) -> list[str]:
    margins = [ratio(y.operating_income, y.revenue) for y in years[-_YEARS - 1 :]]
    if not _moves(margins, up=rising):
        return []
    verb = "risen" if rising else "fallen"
    return [
        f"Operating margin has {verb} {_YEARS} years in a row, from "
        + _typeset(f"{margins[0]:.1%} to {margins[-1]:.1%}.")
    ]


def _moves(values: Sequence[float | None], *, up: bool) -> bool:
    """Whether every step over the last years went the same way."""
    known = [value for value in values if value is not None]
    if len(known) != _YEARS + 1 or len(values) != _YEARS + 1:
        return False
    return all((b > a) if up else (b < a) for a, b in pairwise(known))
