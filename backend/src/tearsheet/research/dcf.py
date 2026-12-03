"""A discounted cash flow model.

Free cash flow to the firm is forecast for ten years and discounted, and a growing perpetuity
covers everything after. What lenders and others are owed is then taken off, which leaves the value
of the shares.

Growth holds for five years, then falls in a straight line to its long-run rate. The operating
margin reaches its target in year five. Depreciation ends at the level that keeps property and
equipment in proportion to revenue, so that growth after year ten has to be paid for.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from statistics import pstdev

from tearsheet.research.financials import Financials, changes, ratio

YEARS = 10
HOLD = 5

EQUITY_PREMIUM = 0.05
LONG_RUN_GROWTH = 0.025
DEFAULT_TAX = 0.21
DEFAULT_YIELD = 0.04
_SMALLEST_GAP = 0.01


@dataclass(frozen=True)
class Assumptions:
    """What the value depends on. Everything is a fraction, and the last three are of revenue."""

    growth: float
    terminal_growth: float
    margin: float
    tax_rate: float
    wacc: float
    capex: float
    depreciation: float
    working_capital: float
    """Extra working capital per dollar of extra revenue."""

    def __post_init__(self) -> None:
        limits = {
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
        if self.wacc - self.terminal_growth < _SMALLEST_GAP - 1e-12:
            raise ValueError("The discount rate must be at least 1 point above long-run growth")


@dataclass(frozen=True)
class Start:
    """Where the forecast begins."""

    revenue: float
    margin: float
    property_ratio: float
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
    """The result. `terminal_share` is the part of the value that lies beyond the forecast."""

    years: list[ForecastYear]
    terminal_value: float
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
    final_depreciation = max(
        0.0, a.capex - start.property_ratio * a.terminal_growth / (1 + a.terminal_growth)
    )
    years: list[ForecastYear] = []
    revenue = start.revenue
    for n in range(1, YEARS + 1):
        fade = max(0, n - HOLD) / (YEARS - HOLD)
        growth = a.growth + (a.terminal_growth - a.growth) * fade
        margin = start.margin + (a.margin - start.margin) * min(1.0, n / HOLD)
        depreciation = a.depreciation + (final_depreciation - a.depreciation) * n / YEARS
        years.append(_forecast(revenue, growth, margin, depreciation, a, (1 + a.wacc) ** n))
        revenue = years[-1].revenue

    after = _forecast(revenue, a.terminal_growth, a.margin, final_depreciation, a, 1.0)
    terminal = after.free_cash_flow / (a.wacc - a.terminal_growth) / (1 + a.wacc) ** YEARS
    enterprise = sum(year.present_value for year in years) + terminal
    equity = enterprise - start.net_claims
    return Valuation(
        years=years,
        terminal_value=terminal,
        enterprise_value=enterprise,
        equity_value=equity,
        per_share=equity / start.shares,
        terminal_share=terminal / enterprise if enterprise > 0 else None,
    )


def _forecast(
    previous: float, growth: float, margin: float, depreciation: float, a: Assumptions, rate: float
) -> ForecastYear:
    revenue = previous * (1 + growth)
    income = revenue * margin
    tax = max(0.0, income) * a.tax_rate
    working_capital = (revenue - previous) * a.working_capital
    cash = income - tax + revenue * (depreciation - a.capex) - working_capital
    return ForecastYear(
        revenue=revenue,
        operating_income=income,
        tax=tax,
        depreciation=revenue * depreciation,
        capex=revenue * a.capex,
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
    cost_of_debt = min(max(paid or risk_free + 0.015, risk_free), risk_free + 0.06)
    weight = market_cap / (market_cap + financials.debt)
    wacc = weight * cost_of_equity + (1 - weight) * cost_of_debt * (1 - tax_rate)
    return CostOfCapital(
        risk_free, beta, EQUITY_PREMIUM, cost_of_equity, cost_of_debt, weight, wacc
    )


def starting_point(financials: Financials) -> Start | None:
    """Return where a forecast would begin, or None if the filings don't say enough."""
    latest = financials.latest
    margin = ratio(latest.operating_income, latest.revenue)
    if latest.revenue is None or margin is None:
        return None
    return Start(
        revenue=latest.revenue,
        margin=margin,
        property_ratio=ratio(latest.fixed_assets, latest.revenue) or 0.0,
        net_claims=financials.net_claims,
        shares=financials.shares,
    )


def default_assumptions(financials: Financials, capital: CostOfCapital) -> Assumptions:
    """Fill the model in from a company's own recent history."""
    latest = financials.latest
    margin = financials.average("operating_income") or ratio(
        latest.operating_income, latest.revenue
    )
    working = ratio(financials.working_capital, latest.revenue)
    capex = financials.average("capex") or 0.0
    depreciation = financials.average("depreciation")
    return Assumptions(
        growth=_round(_within(financials.growth() or LONG_RUN_GROWTH, -0.05, 0.20)),
        terminal_growth=LONG_RUN_GROWTH,
        margin=_round(_within(margin or 0.0, -0.5, 0.8)),
        tax_rate=_round(_within(usual_tax_rate(financials), 0.1, 0.35)),
        wacc=_round(_within(capital.wacc, 0.05, 0.2)),
        capex=_round(_within(capex, 0.0, 0.5)),
        # Without a figure, assume that investment just replaces what wears out.
        depreciation=_round(_within(capex if depreciation is None else depreciation, 0.0, 0.5)),
        working_capital=_round(_within(working or 0.0, -0.2, 0.3)),
    )


def usual_tax_rate(financials: Financials) -> float:
    """Return the middle tax rate of recent years, or the US federal rate."""
    rates = sorted(y.tax_rate for y in financials.years[-5:] if y.tax_rate is not None)
    return rates[len(rates) // 2] if rates else DEFAULT_TAX


def scenarios(financials: Financials, base: Assumptions) -> dict[str, Assumptions]:
    """Return a pessimistic and an optimistic version of the base case.

    Growth and margin move by as much as they have usually varied at this company, within limits.
    The discount rate moves by one point.
    """
    recent = financials.years[-6:]
    growth = _spread(changes([year.revenue for year in recent]), 0.02, 0.08)
    margins = [ratio(year.operating_income, year.revenue) for year in recent]
    margin = _spread([m for m in margins if m is not None], 0.01, 0.06)

    def shifted(direction: int) -> Assumptions:
        return replace(
            base,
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
        return value(start, replace(base, growth=growth)).per_share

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
