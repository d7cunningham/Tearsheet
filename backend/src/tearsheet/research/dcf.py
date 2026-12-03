"""A discounted cash flow model.

Free cash flow to the firm is forecast for ten years and discounted, and a growing perpetuity
covers everything after. What lenders and others are owed is then taken off, which leaves the value
of the shares.

The first two years grow as analysts expect. The next three share one rate, which then falls in a
straight line to its long-run level. The operating margin reaches its target in year five.
Investment ends at the level that keeps property in proportion to revenue, so growth has to be paid
for.

Cash arrives through the year and not at its end, so it is discounted from the middle. What comes
after year ten is the average of a growing perpetuity and a multiple of EBITDA.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from statistics import mean, pstdev
from typing import Any

from tearsheet.research.financials import Financials, Year, changes, ratio

YEARS = 10
HOLD = 5

# Between the two best-known estimates: 5.0% by Kroll and 4.1% by Damodaran, both September 2026.
EQUITY_PREMIUM = 0.045
LONG_RUN_GROWTH = 0.025
DEFAULT_MULTIPLE = 12.0
_MULTIPLE_LIMITS = (6.0, 16.0)
_GROWTH_LIMITS = (-0.05, 0.20)
# Hardly any company this large keeps growing faster than this for long.
_LARGE, _LARGE_GROWTH = 50e9, 0.10
WACC_LIMITS = (0.06, 0.20)
# No company borrows as cheaply as the government.
_SPREADS = (0.01, 0.06)
_SAME_REVENUE = 0.05
DEFAULT_TAX = 0.21
DEFAULT_YIELD = 0.04
_SMALLEST_GAP = 0.01


@dataclass(frozen=True)
class Assumptions:
    """What the value depends on. Fractions, except for the exit multiple."""

    first_growth: float
    second_growth: float
    growth: float
    """In years three to five."""
    terminal_growth: float
    margin: float
    tax_rate: float
    wacc: float
    capex: float
    """This and depreciation are shares of revenue."""
    depreciation: float
    working_capital: float
    """Extra working capital per dollar of extra revenue."""
    exit_multiple: float
    """What the business would sell for after year ten, as a multiple of EBITDA."""

    def __post_init__(self) -> None:
        limits = {
            "first_growth": (-0.5, 2.0),
            "second_growth": (-0.5, 2.0),
            "growth": (-0.5, 1.0),
            "terminal_growth": (-0.05, 0.06),
            "margin": (-1.0, 1.0),
            "tax_rate": (0.0, 0.6),
            "wacc": (0.03, 0.4),
            "capex": (0.0, 1.0),
            "depreciation": (0.0, 1.0),
            "working_capital": (-1.0, 1.0),
        }
        for name, (low, high) in limits.items():
            if not low <= getattr(self, name) <= high:
                words = name.replace("_", " ").replace("wacc", "discount rate")
                raise ValueError(f"The {words} must be between {low:.0%} and {high:.0%}")
        if not 1.0 <= self.exit_multiple <= 50.0:
            raise ValueError("The exit multiple must be between 1 and 50")
        if self.wacc - self.terminal_growth < _SMALLEST_GAP - 1e-12:
            raise ValueError("The discount rate must be at least 1 point above long-run growth")


@dataclass(frozen=True)
class Start:
    """Where the forecast begins."""

    revenue: float
    margin: float
    property_ratio: float
    amortization: float
    """Of intangible assets, as a share of revenue. Mostly acquired, so it isn't replaced."""
    net_claims: float
    shares: float


@dataclass(frozen=True)
class ForecastYear:
    """One year of the forecast, in dollars."""

    revenue: float
    operating_income: float
    tax: float
    depreciation: float
    capex: float
    working_capital: float
    free_cash_flow: float
    present_value: float


@dataclass(frozen=True)
class Valuation:
    """The result. `terminal_share` is the part of the value that lies beyond the forecast.

    `terminal_value` is the average of the two estimates after it, all as of today.
    """

    years: list[ForecastYear]
    terminal_value: float
    by_growth: float
    by_multiple: float | None
    implied_multiple: float | None
    """The multiple of EBITDA that the perpetuity amounts to."""
    enterprise_value: float
    equity_value: float
    per_share: float
    terminal_share: float | None


@dataclass(frozen=True)
class CostOfCapital:
    """How the discount rate was built."""

    risk_free: float
    beta: float
    equity_premium: float
    cost_of_equity: float
    cost_of_debt: float
    equity_weight: float
    wacc: float


def value(start: Start, a: Assumptions) -> Valuation:
    """Value a company under a set of assumptions."""
    final = long_run_levels(start, a)
    ending = final.ending
    years: list[ForecastYear] = []
    revenue = start.revenue
    for n, growth in enumerate(growth_path(a), 1):
        done = n / YEARS
        margin = start.margin + (a.margin - start.margin) * min(1.0, n / HOLD) + ending * done
        depreciation = a.depreciation + (final.depreciation - a.depreciation) * done
        needed = depreciation - ending * (1 - done) + start.property_ratio * growth / (1 + growth)
        capex = a.capex + (final.capex - a.capex) * done
        if growth > 0:
            capex = max(capex, needed)
        rate = (1 + a.wacc) ** (n - 0.5)
        years.append(_forecast(revenue, growth, margin, depreciation, capex, a, rate))
        revenue = years[-1].revenue

    last = years[-1]
    margin = a.margin + ending
    after = _forecast(revenue, a.terminal_growth, margin, final.depreciation, final.capex, a, 1.0)
    perpetuity = after.free_cash_flow / (a.wacc - a.terminal_growth) * (1 + a.wacc) ** 0.5
    ebitda = last.operating_income + last.depreciation
    today = (1 + a.wacc) ** YEARS
    by_growth = perpetuity / today
    by_multiple = a.exit_multiple * ebitda / today if ebitda > 0 else None
    terminal = by_growth if by_multiple is None else (by_growth + by_multiple) / 2
    enterprise = sum(year.present_value for year in years) + terminal
    equity = enterprise - start.net_claims
    return Valuation(
        years=years,
        terminal_value=terminal,
        by_growth=by_growth,
        by_multiple=by_multiple,
        implied_multiple=perpetuity / ebitda if ebitda > 0 else None,
        enterprise_value=enterprise,
        equity_value=equity,
        per_share=equity / start.shares,
        terminal_share=terminal / enterprise if enterprise > 0 else None,
    )


@dataclass(frozen=True)
class Levels:
    """Where investment ends up in year ten. Everything is a share of revenue."""

    upkeep: float
    """What long-run growth needs on top of replacing what wears out."""
    capex: float
    depreciation: float
    ending: float
    """Acquired intangibles are written off once. The margin rises as this cost ends."""


def long_run_levels(start: Start, a: Assumptions) -> Levels:
    """Work out the investment that keeps property in proportion to revenue."""
    upkeep = start.property_ratio * a.terminal_growth / (1 + a.terminal_growth)
    capex = min(a.capex, max(0.0, a.depreciation + upkeep))
    depreciation = max(0.0, capex - upkeep)
    ending = min(start.amortization, max(0.0, a.depreciation - depreciation))
    return Levels(upkeep, capex, depreciation, ending)


def growth_path(a: Assumptions) -> list[float]:
    """Return the growth in revenue in each year of the forecast."""
    fade = [max(0, n - HOLD) / (YEARS - HOLD) for n in range(3, YEARS + 1)]
    later = [a.growth + (a.terminal_growth - a.growth) * share for share in fade]
    return [a.first_growth, a.second_growth, *later]


def _forecast(
    previous: float,
    growth: float,
    margin: float,
    depreciation: float,
    capex: float,
    a: Assumptions,
    rate: float,
) -> ForecastYear:
    revenue = previous * (1 + growth)
    income = revenue * margin
    tax = max(0.0, income) * a.tax_rate
    working_capital = (revenue - previous) * a.working_capital
    cash = income - tax + revenue * (depreciation - capex) - working_capital
    return ForecastYear(
        revenue=revenue,
        operating_income=income,
        tax=tax,
        depreciation=revenue * depreciation,
        capex=revenue * capex,
        working_capital=working_capital,
        free_cash_flow=cash,
        present_value=cash / rate,
    )


def cost_of_capital(
    financials: Financials, market_cap: float, beta: float, risk_free: float, tax_rate: float
) -> CostOfCapital:
    """Estimate the return that investors require, weighted over shares and debt."""
    cost_of_equity = risk_free + beta * EQUITY_PREMIUM
    paid = ratio(financials.latest.interest_expense, financials.debt)
    # Interest over debt is distorted when debt changed during the year, so it is kept in a band.
    low, high = _SPREADS
    cost_of_debt = _within(paid or risk_free + 0.015, risk_free + low, risk_free + high)
    weight = market_cap / (market_cap + financials.debt)
    wacc = weight * cost_of_equity + (1 - weight) * cost_of_debt * (1 - tax_rate)
    return CostOfCapital(
        risk_free, beta, EQUITY_PREMIUM, cost_of_equity, cost_of_debt, weight, wacc
    )


def starting_point(financials: Financials) -> Start | None:
    """Return where a forecast would begin, or None if the filings don't say enough."""
    latest = financials.latest
    margin = _lasting_margin(latest)
    if latest.revenue is None or margin is None:
        return None
    return Start(
        revenue=latest.revenue,
        margin=margin,
        property_ratio=ratio(latest.fixed_assets, latest.revenue) or 0.0,
        amortization=ratio(financials.amortization, latest.revenue) or 0.0,
        net_claims=financials.net_claims,
        shares=financials.shares,
    )


def default_assumptions(
    financials: Financials,
    capital: CostOfCapital,
    street: dict[str, Any] | None = None,
    peer_multiple: float | None = None,
) -> Assumptions:
    """Fill the model in from analysts' forecasts of revenue and the company's recent history."""
    latest = financials.latest
    past = financials.growth()
    expected = expected_growth(financials, street)
    if expected:
        first, second = expected
        growth = second if past is None else (second + past) / 2
    else:
        first = second = growth = LONG_RUN_GROWTH if past is None else past
    low, high = _GROWTH_LIMITS
    later = _within(growth, low, high)
    if not expected:
        first = second = later
    if (latest.revenue or 0.0) > _LARGE:
        later = min(later, _LARGE_GROWTH)

    depreciation = financials.average("depreciation")
    capex = financials.average("capex")
    if capex is None:
        # Nobody spends nothing. Replace what wears out, and pay for long-run growth.
        property_ratio = ratio(latest.fixed_assets, latest.revenue) or 0.0
        capex = (depreciation or 0.0) + property_ratio * LONG_RUN_GROWTH / (1 + LONG_RUN_GROWTH)
    working = ratio(financials.working_capital, latest.revenue)
    return Assumptions(
        first_growth=_round(_within(first, -0.5, 2.0)),
        second_growth=_round(_within(second, -0.5, 2.0)),
        growth=_round(later),
        terminal_growth=LONG_RUN_GROWTH,
        margin=_round(_within(_usual_margin(financials), -0.5, 0.8)),
        tax_rate=_round(_within(usual_tax_rate(financials), 0.1, 0.35)),
        wacc=_round(_within(capital.wacc, *WACC_LIMITS)),
        capex=_round(_within(capex, 0.0, 0.5)),
        # Without a figure, assume that investment just replaces what wears out.
        depreciation=_round(_within(capex if depreciation is None else depreciation, 0.0, 0.5)),
        working_capital=_round(_within(working or 0.0, -0.2, 0.3)),
        exit_multiple=round(_within(peer_multiple or DEFAULT_MULTIPLE, *_MULTIPLE_LIMITS), 1),
    )


def expected_growth(
    financials: Financials, street: dict[str, Any] | None
) -> tuple[float, float] | None:
    """Return the growth that analysts expect over the next twelve months and the year after.

    Their figures are for fiscal years, so the next twelve months are part of one and part of the
    next. They are only used if the year they grow from is one of the company's own.
    """
    rows = {row["period"]: row for row in (street or {}).get("estimates", [])}
    this, following = rows.get("This year", {}), rows.get("Next year", {})
    revenue, growth, after = (
        this.get("revenue"), this.get("revenue_growth"), following.get("revenue"),
    )  # fmt: skip
    latest = financials.latest
    if not revenue or not after or growth is None or growth <= -1 or not latest.revenue:
        return None
    before = revenue / (1 + growth)
    for year in reversed(financials.years[-2:]):
        if year.revenue and abs(before / year.revenue - 1) < _SAME_REVENUE:
            elapsed = _within((latest.end - year.end).days / 365.25, 0.0, 1.0)
            ahead = (1 - elapsed) * revenue + elapsed * after
            return ahead / latest.revenue - 1, after / revenue - 1
    return None


def _lasting_margin(year: Year) -> float | None:
    """Return the operating margin before one-off charges, as analysts look at it."""
    if year.operating_income is None:
        return None
    charges = max(year.impairments or 0.0, 0.0) + max(year.restructuring or 0.0, 0.0)
    return ratio(year.operating_income + charges, year.revenue)


def _usual_margin(financials: Financials) -> float:
    """Return the middle between the latest margin and the average of three fiscal years.

    The latest alone could be a peak, and the average alone ignores what has changed since. A loss
    is only the latest if earlier years don't say otherwise.
    """
    latest = _lasting_margin(financials.latest)
    known = [m for m in map(_lasting_margin, financials.years[-3:]) if m is not None]
    if not known:
        return latest or 0.0
    average = mean(known)
    return average if latest is None or latest <= 0 else (average + latest) / 2


def usual_tax_rate(financials: Financials) -> float:
    """Return the middle tax rate of recent years, or the US federal rate."""
    rates = sorted(y.tax_rate for y in financials.years[-5:] if y.tax_rate is not None)
    return rates[len(rates) // 2] if rates else DEFAULT_TAX


def scenarios(financials: Financials, base: Assumptions) -> dict[str, Assumptions]:
    """Return a pessimistic and an optimistic version of the base case.

    Growth and margin move by as much as they have usually varied at this company, within limits.
    The first two years move by half of that, as analysts know more about them. The discount rate
    moves by one point, and the exit multiple by two.
    """
    recent = financials.years[-6:]
    growth = _spread(changes([year.revenue for year in recent]), 0.02, 0.08)
    margins = [_lasting_margin(year) for year in recent]
    margin = _spread([m for m in margins if m is not None], 0.01, 0.06)

    def shifted(direction: int) -> Assumptions:
        near = direction * growth / 2
        return replace(
            base,
            first_growth=_round(_within(base.first_growth + near, -0.5, 2.0)),
            second_growth=_round(_within(base.second_growth + near, -0.5, 2.0)),
            exit_multiple=round(base.exit_multiple + direction * 2, 1),
            growth=_round(_within(base.growth + direction * growth, -0.5, 1.0)),
            margin=_round(_within(base.margin + direction * margin, -1.0, 1.0)),
            wacc=_round(max(base.wacc - direction * 0.01, base.terminal_growth + 0.02)),
        )

    return {"bear": shifted(-1), "base": base, "bull": shifted(1)}


def sensitivity(
    start: Start, base: Assumptions
) -> tuple[list[float], list[float], list[list[float | None]]]:
    """Return the value per share for discount rates (rows) and long-run growth rates (columns)."""
    rates = [_round(base.wacc + step) for step in (-0.02, -0.01, 0.0, 0.01, 0.02)]
    growths = [_round(base.terminal_growth + step) for step in (-0.01, -0.005, 0.0, 0.005, 0.01)]

    def cell(wacc: float, growth: float) -> float | None:
        try:
            return value(start, replace(base, wacc=wacc, terminal_growth=growth)).per_share
        except ValueError:
            return None

    return rates, growths, [[cell(rate, growth) for growth in growths] for rate in rates]


def implied_growth(start: Start, base: Assumptions, price: float) -> float | None:
    """Return the growth over the first five years that would justify the current price."""
    low, high = -0.5, 1.0

    def worth(growth: float) -> float:
        same = replace(base, first_growth=growth, second_growth=growth, growth=growth)
        return value(start, same).per_share

    if not worth(low) < price < worth(high):
        return None
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (middle, high) if worth(middle) < price else (low, middle)
    return (low + high) / 2


def _spread(values: Sequence[float], low: float, high: float) -> float:
    return _within(pstdev(values) if len(values) > 1 else low, low, high)


def _within(number: float, low: float, high: float) -> float:
    return min(max(number, low), high)


def _round(number: float) -> float:
    return round(number, 4)
