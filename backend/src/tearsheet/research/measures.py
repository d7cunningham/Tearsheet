"""The figures behind the score, for one company on one day.

Only what had been filed before the day and traded by its close is used. The same code gives
today's scores and those of any day in the past.
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.fundamentals import MAX_AGE, Fundamentals
from tearsheet.data.loader import load_market
from tearsheet.data.tone import Tone
from tearsheet.research.financials import add, add_up_debt, debt_is_known, ratio

_MONTH, _HALF_YEAR, _YEAR = 21, 126, 252
_STALE = np.timedelta64(7, "D")
_REFRESH = timedelta(days=90)


class PriceHistory:
    """One company's closing prices and total return, by day."""

    def __init__(self, cache: Cache, ticker: str, end: date | None = None) -> None:
        market = load_market(cache, [ticker], end=end)
        self.dates = market.dates
        self.close = market.last_close[:, 0]
        self.index = self.close * market.return_factor[:, 0]

    def place(self, day: date) -> int | None:
        """Return the row of the last close up to a day, or None if it isn't recent."""
        when = np.datetime64(day)
        at = int(np.searchsorted(self.dates, when, side="right")) - 1
        return at if at >= 0 and when - self.dates[at] <= _STALE else None

    def momentum(self, at: int, days: int) -> float | None:
        """Return the total return from `days` ago to a month ago."""
        if at < days:
            return None
        return float(self.index[at - _MONTH] / self.index[at - days] - 1)


@dataclass(frozen=True)
class Figures:
    """What the filings say, in dollars."""

    net_income: float | None
    net_income_before: float | None
    revenue: float | None
    revenue_before: float | None
    revenue_3y: float | None
    gross_profit: float | None
    operating_income: float | None
    depreciation: float | None
    interest: float | None
    operating_cash_flow: float | None
    capex: float | None
    assets: float | None
    assets_before: float | None
    equity: float | None
    debt: float | None
    debt_before: float
    net_claims: float | None


def read_figures(company: Fundamentals, as_of: date) -> Figures:
    """Look up everything the measures need."""

    def now(item: str) -> float | None:
        found = company.latest(item, as_of)
        return found.value if found else None

    def before(item: str, years: int = 1) -> float | None:
        found = company.earlier(item, as_of, years)
        return found.value if found else None

    # These gaps follow from other figures, as in `financials`.
    interest, operating = now("interest_expense"), now("operating_income")
    if operating is None:
        operating = add(now("pretax_income"), interest or 0.0)
    depreciation = now("depreciation_and_amortization")
    if depreciation is None:
        depreciation = add(now("depreciation"), now("amortization_of_intangibles") or 0.0)
    revenue, gross = now("revenue"), now("gross_profit")
    cost = now("cost_of_revenue")
    if gross is None and revenue is not None and cost is not None:
        gross = revenue - cost

    assets = now("total_assets")
    debt: float | None = add_up_debt(lambda item: company.latest(item, as_of))
    if not debt_is_known(debt or 0.0, interest, assets):
        debt = None
    cash = sum(now(i) or 0.0 for i in ("cash", "short_term_investments", "long_term_securities"))
    others = sum(now(i) or 0.0 for i in ("minority_interest", "preferred_stock"))
    return Figures(
        net_income=now("net_income"),
        net_income_before=before("net_income"),
        revenue=revenue,
        revenue_before=before("revenue"),
        revenue_3y=before("revenue", 3),
        gross_profit=gross,
        operating_income=operating,
        depreciation=depreciation,
        interest=interest,
        operating_cash_flow=now("operating_cash_flow"),
        capex=now("capex"),
        assets=assets,
        assets_before=before("total_assets"),
        equity=now("equity"),
        debt=debt,
        debt_before=add_up_debt(lambda item: company.earlier(item, as_of)),
        net_claims=None if debt is None else debt + others - cash,
    )


def fundamental_measures(f: Figures, market_value: float | None) -> dict[str, float | None]:
    """Turn figures into ratios. A ratio that would mislead is None."""
    ebitda = add(f.operating_income, f.depreciation)
    # A company that doesn't report its spending has almost always spent something.
    free_cash = _less(f.operating_cash_flow, f.capex)
    enterprise = add(market_value, f.net_claims)
    leverage = ratio(f.debt, f.assets)
    # Before a merger, the new parent is often an empty company.
    grown = f.assets is not None and (f.assets_before or 0.0) < f.assets / 10
    leverage_before = None if grown else ratio(f.debt_before, f.assets_before)
    three_years = ratio(f.revenue, f.revenue_3y)
    return {
        "earnings_yield": ratio(f.net_income, market_value),
        "cash_yield": ratio(free_cash, market_value),
        "ebitda_yield": ratio(ebitda, enterprise),
        "book_yield": ratio(f.equity, market_value),
        "gross_profitability": ratio(f.gross_profit, f.assets),
        "return_on_equity": ratio(f.net_income, f.equity),
        "return_on_assets": ratio(f.net_income, f.assets),
        "cash_backing": ratio(_less(f.operating_cash_flow, f.net_income), f.assets),
        "revenue_growth": _less(ratio(f.revenue, f.revenue_before), 1.0),
        "revenue_growth_3y": (
            None if three_years is None or three_years <= 0 else three_years ** (1 / 3) - 1
        ),
        "profit_change": ratio(_less(f.net_income, f.net_income_before), f.assets),
        "debt_to_assets": leverage,
        # Debt that appears from nothing is usually a change in how it is reported.
        "debt_change": (
            _less(leverage, leverage_before) if bool(f.debt) == bool(f.debt_before) else None
        ),
        "interest_cover": ratio(f.operating_income, f.interest),
        "equity_to_assets": ratio(f.equity, f.assets),
    }


def tone_measures(latest: Tone | None, before: Tone | None) -> dict[str, float | None]:
    """Measure an annual report's wording, and how it differs from the one before."""

    def change(category: str) -> float | None:
        if latest is None or before is None:
            return None
        return _less(ratio(latest.share(category), before.share(category)), 1.0)

    return {
        "negative_words": latest.share("negative") if latest else None,
        "negative_change": change("negative"),
        "uncertainty_change": change("uncertainty"),
    }


class CompanyMeasures:
    """Measures one company on any day, rereading its filings only when there are new ones."""

    def __init__(
        self,
        prices: PriceHistory,
        company: Fundamentals | None,
        splits: Sequence[tuple[date, float]],
    ) -> None:
        self._prices = prices
        self._company = company
        self._splits = splits
        self._filed = company.filing_dates() if company else []
        self._read: tuple[int, date, Figures] | None = None

    def on(self, day: date) -> dict[str, float | None] | None:
        """Return the measures that need prices and financials, or None without a price.

        The market value comes with them, but isn't a measure itself.
        """
        at = self._prices.place(day)
        if at is None:
            return None
        found: dict[str, float | None] = {
            "return_12m": self._prices.momentum(at, _YEAR),
            "return_6m": self._prices.momentum(at, _HALF_YEAR),
        }
        if self._company is not None:
            shares = self._company.shares_outstanding(day, self._splits)
            value = shares.value * float(self._prices.close[at]) if shares else None
            found |= fundamental_measures(self._figures(self._company, day), value)
            found["market_value"] = value
        return found

    def _figures(self, company: Fundamentals, day: date) -> Figures:
        known = bisect_right(self._filed, day - timedelta(days=1))
        if (
            self._read is None
            or self._read[0] != known
            or not timedelta(0) <= day - self._read[1] <= _REFRESH
        ):
            self._read = (known, day, read_figures(company, day))
        return self._read[2]


def tone_on(reports: pd.DataFrame, day: date) -> tuple[Tone | None, Tone | None]:
    """Return the tone of the last two annual reports filed before a day.

    `reports` holds the word counts of one company's filings, sorted by `filed`.
    """
    filed = reports["filed"]
    known = int(filed.searchsorted(pd.Timestamp(day), side="left"))
    if known == 0 or pd.Timestamp(day) - filed.iloc[known - 1] > pd.Timedelta(MAX_AGE):
        return None, None
    latest = _tone(reports, known - 1)
    for earlier in range(known - 2, -1, -1):
        gap = filed.iloc[known - 1] - filed.iloc[earlier]
        if gap > pd.Timedelta(days=200):  # Not the same report filed twice.
            return latest, _tone(reports, earlier) if gap <= pd.Timedelta(days=550) else None
    return latest, None


def _tone(reports: pd.DataFrame, at: int) -> Tone:
    row = reports.iloc[at]
    return Tone(**{name: int(row[name]) for name in Tone.__dataclass_fields__})


def _less(value: float | None, other: float | None) -> float | None:
    return None if value is None or other is None else value - other
