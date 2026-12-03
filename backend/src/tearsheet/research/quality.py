"""Signs that earnings may be weaker than they look.

Each check compares reported profit with something harder to flatter. A flag is a reason to read the
notes, not proof of anything.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean
from typing import Literal

from tearsheet.data.company import Filing
from tearsheet.research.financials import Year, ratio

ACCRUALS_LIMIT = 0.05
CONVERSION_LIMIT = 0.7
GROWTH_GAP = 0.10
COMPENSATION_LIMIT = 0.25
CHARGE_YEARS = 3
CHARGE_SIZE = 0.005
_RECENT = timedelta(days=730)


@dataclass(frozen=True)
class Check:
    """One check. `unknown` means the filings don't have what it needs."""

    name: str
    status: Literal["flag", "ok", "unknown"]
    detail: str


def check_quality(
    years: Sequence[Year], filings: Sequence[Filing], today: date, finance: bool
) -> list[Check]:
    """Run every check on fiscal years, given oldest first, and recent 8-K filings."""
    checks = [_restatements(filings, today)]
    if finance:
        return checks  # The others rest on cash flow, which for a bank is mostly lending.
    return [
        _accruals(years),
        _conversion(years),
        _against_sales(years, "receivables", "Receivables"),
        _against_sales(years, "inventory", "Inventory"),
        _special_charges(years),
        _compensation(years),
        *checks,
    ]


def _accruals(years: Sequence[Year]) -> Check:
    name = "Accruals"
    if len(years) < 2:
        return _unknown(name)
    last, before = years[-1], years[-2]
    if (
        last.net_income is None
        or last.operating_cash_flow is None
        or not last.total_assets
        or not before.total_assets
    ):
        return _unknown(name)
    share = (last.net_income - last.operating_cash_flow) / mean(
        (last.total_assets, before.total_assets)
    )
    return Check(
        name,
        "flag" if share > ACCRUALS_LIMIT else "ok",
        f"Profit was {_gap(share)} operating cash flow by {abs(share):.1%} of assets in the last "
        f"fiscal year. Above {ACCRUALS_LIMIT:.0%}, much of the profit hasn't turned into cash.",
    )


def _gap(share: float) -> str:
    return "above" if share > 0 else "below"


def _conversion(years: Sequence[Year]) -> Check:
    name = "Cash conversion"
    recent = years[-3:]
    profit = [y.net_income for y in recent if y.net_income is not None]
    cash = [y.operating_cash_flow for y in recent if y.operating_cash_flow is not None]
    if len(recent) < 3 or len(profit) < 3 or len(cash) < 3 or sum(profit) <= 0:
        return _unknown(name)
    share = sum(cash) / sum(profit)
    return Check(
        name,
        "flag" if share < CONVERSION_LIMIT else "ok",
        f"Operating cash flow was {share:.0%} of profit over three years. It is usually above "
        f"100%, because depreciation lowers profit but not cash.",
    )


def _against_sales(years: Sequence[Year], item: str, name: str) -> Check:
    if len(years) < 2:
        return _unknown(name)
    last, before = years[-1], years[-2]
    now, then = getattr(last, item), getattr(before, item)
    change, sales = ratio(now, then), ratio(last.revenue, before.revenue)
    if change is None or sales is None:
        return _unknown(name)
    reason = (
        "Sales may have been booked early or customers may be paying late."
        if item == "receivables"
        else "Goods may not be selling as planned, or it may be stocking up on purpose."
    )
    flagged = change - sales > GROWTH_GAP and now > 0.02 * (last.revenue or 0)
    return Check(
        name,
        "flag" if flagged else "ok",
        f"{name} changed by {change - 1:+.0%} and revenue by {sales - 1:+.0%}."
        + (f" {reason}" if flagged else ""),
    )


def _special_charges(years: Sequence[Year]) -> Check:
    name = "Recurring one-time charges"
    recent = years[-5:]
    if len(recent) < CHARGE_YEARS or all(
        y.restructuring is None and y.impairments is None for y in recent
    ):
        return Check(name, "ok", "No restructuring or impairment charges in the last five years.")
    sizes = [
        (year.restructuring or 0.0) + (year.impairments or 0.0) for year in recent if year.revenue
    ]
    notable = [
        size
        for size, year in zip(sizes, [y for y in recent if y.revenue], strict=True)
        if size > CHARGE_SIZE * (year.revenue or 0.0)
    ]
    return Check(
        name,
        "flag" if len(notable) >= CHARGE_YEARS else "ok",
        f"Restructuring and impairments passed {CHARGE_SIZE:.1%} of revenue in {len(notable)} of "
        f"the last {len(recent)} years, and came to ${sum(sizes) / 1e6:,.0f} million in all.",
    )


def _compensation(years: Sequence[Year]) -> Check:
    name = "Pay in shares"
    share = ratio(years[-1].stock_compensation, years[-1].operating_cash_flow) if years else None
    if share is None:
        return _unknown(name)
    return Check(
        name,
        "flag" if share > COMPENSATION_LIMIT else "ok",
        f"Stock compensation was {share:.0%} of operating cash flow. It costs no cash, but "
        f"shareholders pay for it through dilution or buybacks.",
    )


def _restatements(filings: Sequence[Filing], today: date) -> Check:
    name = "Restatements and auditor changes"
    recent = [f for f in filings if f.form == "8-K" and today - _RECENT <= f.filed <= today]
    found = [
        f"{words} on {filing.filed}"
        for filing in recent
        for item, words in (("4.02", "withdrew earlier accounts"), ("4.01", "changed auditor"))
        if item in filing.items.split(",")
    ]
    if not found:
        return Check(name, "ok", "None reported in the last two years.")
    return Check(name, "flag", f"The company {', and '.join(found)}.")


def _unknown(name: str) -> Check:
    return Check(name, "unknown", "The filings don't report what this needs.")
