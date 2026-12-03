"""A company's figures as an analyst would lay them out, from its filings.

Everything takes an `as_of` date and uses only what had been filed before it.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from statistics import mean

from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError
from tearsheet.data.fundamentals import Fundamentals, Value
from tearsheet.data.loader import load_fundamentals, load_splits

_SAME_YEAR = timedelta(days=10)


@dataclass(frozen=True)
class Year:
    """One period's figures in dollars. Anything not reported is None."""

    end: date
    revenue: float | None
    gross_profit: float | None
    operating_income: float | None
    net_income: float | None
    pretax_income: float | None
    income_tax: float | None
    interest_expense: float | None
    depreciation: float | None
    research: float | None
    stock_compensation: float | None
    restructuring: float | None
    impairments: float | None
    operating_cash_flow: float | None
    capex: float | None
    dividends: float | None
    buybacks: float | None
    acquisitions: float | None
    receivables: float | None
    inventory: float | None
    total_assets: float | None
    equity: float | None
    fixed_assets: float | None

    @property
    def ebitda(self) -> float | None:
        """Operating income before depreciation and amortisation."""
        return add(self.operating_income, self.depreciation)

    @property
    def free_cash_flow(self) -> float | None:
        """Operating cash flow less capital expenditure.

        Unknown if the spending is, since nearly every company has some.
        """
        if self.operating_cash_flow is None or self.capex is None:
            return None
        return self.operating_cash_flow - self.capex

    @property
    def tax_rate(self) -> float | None:
        """Income tax as a share of pretax income, if both were positive."""
        rate = ratio(self.income_tax, self.pretax_income)
        return rate if rate is not None and 0 <= rate < 1 else None


_ITEMS = {
    "revenue": "revenue",
    "gross_profit": "gross_profit",
    "operating_income": "operating_income",
    "net_income": "net_income",
    "pretax_income": "pretax_income",
    "income_tax": "income_tax",
    "interest_expense": "interest_expense",
    "depreciation": "depreciation_and_amortization",
    "research": "research_and_development",
    "stock_compensation": "stock_compensation",
    "restructuring": "restructuring",
    "impairments": "impairments",
    "operating_cash_flow": "operating_cash_flow",
    "capex": "capex",
    "dividends": "dividends_paid",
    "buybacks": "buybacks",
    "acquisitions": "acquisitions",
    "receivables": "receivables",
    "inventory": "inventory",
    "total_assets": "total_assets",
    "equity": "equity",
    "fixed_assets": "property",
}


# Used only to fill gaps.
_PARTS = {
    "_depreciation": "depreciation",
    "_amortization": "amortization_of_intangibles",
    "_charges": "restructuring_and_impairments",
}


_NOTABLE_INTEREST, _HIGHEST_RATE = 0.004, 0.15


@dataclass(frozen=True)
class Financials:
    """What was known about a company on a date.

    `latest` covers the trailing twelve months, with the most recent balance sheet. `years` holds
    fiscal years, oldest first.
    """

    latest: Year
    years: list[Year]
    shares: float
    debt: float
    cash: float
    minority_interest: float
    preferred_stock: float
    working_capital: float | None
    amortization: float | None
    """Of intangible assets over the trailing twelve months."""

    @property
    def net_claims(self) -> float:
        """What stands between the value of the business and that of its shares."""
        return self.debt + self.minority_interest + self.preferred_stock - self.cash

    @property
    def debt_known(self) -> bool:
        """Whether `debt` seems complete."""
        return debt_is_known(self.debt, self.latest.interest_expense, self.latest.total_assets)

    def average(self, name: str, over: str = "revenue", years: int = 3) -> float | None:
        """Return the average of one figure as a share of another over recent fiscal years."""
        shares = [ratio(getattr(y, name), getattr(y, over)) for y in self.years[-years:]]
        known = [share for share in shares if share is not None]
        return mean(known) if known else None

    def growth(self, years: int = 3) -> float | None:
        """Return the yearly growth in revenue over recent fiscal years."""
        known = [year.revenue for year in self.years if year.revenue and year.revenue > 0]
        span = min(years, len(known) - 1)
        if span < 1:
            return None
        return float((known[-1] / known[-1 - span]) ** (1 / span) - 1)


def load_financials(cache: Cache, ticker: str, as_of: date) -> Financials:
    """Build a company's figures from cached filings."""
    company = load_fundamentals(cache, ticker)
    shares = company.shares_outstanding(as_of, load_splits(cache, ticker))
    if shares is None:
        raise DataError(
            f"{ticker} has no usable total share count in the SEC's data. A few companies with "
            "several share classes only report each class on its own."
        )
    annual = company.annual("revenue", as_of) or company.annual("net_income", as_of)
    ends = [value.period_end for value in annual][-10:]
    if not ends:
        raise DataError(f"{ticker} hasn't filed an annual report with readable figures")
    tables = {name: company.annual(item, as_of) for name, item in (_ITEMS | _PARTS).items()}
    years = [
        _year(
            end,
            {
                name: next((v.value for v in values if abs(v.period_end - end) <= _SAME_YEAR), None)
                for name, values in tables.items()
            },
        )
        for end in ends
    ]
    current = {name: company.latest(item, as_of) for name, item in (_ITEMS | _PARTS).items()}
    base = current["revenue"] or current["net_income"]
    latest = _year(
        base.period_end if base else ends[-1],
        {name: value.value if value else None for name, value in current.items()},
    )
    return Financials(
        latest=latest,
        years=years,
        shares=shares.value,
        debt=total_debt(company, as_of),
        cash=sum(
            _value(company, item, as_of)
            for item in ("cash", "short_term_investments", "long_term_securities")
        ),
        minority_interest=_value(company, "minority_interest", as_of),
        preferred_stock=_value(company, "preferred_stock", as_of),
        working_capital=_working_capital(company, as_of),
        amortization=value.value if (value := current["_amortization"]) else None,
    )


def total_debt(company: Fundamentals, as_of: date) -> float:
    """Add up borrowings, whichever way a company reports them. Leases are left out."""
    return add_up_debt(lambda item: company.latest(item, as_of))


def add_up_debt(lookup: Callable[[str], Value | None]) -> float:
    """Add up borrowings from a function that returns balance sheet items."""

    def get(item: str) -> float | None:
        found = lookup(item)
        return found.value if found else None

    short = get("debt_current_total")
    if short is None:
        short = (get("debt_long_term_current") or 0.0) + (get("short_term_borrowings") or 0.0)
    long = get("debt_noncurrent")
    if long is not None:
        return long + short
    # This total already contains the part due within a year.
    whole = get("debt_long_term_total")
    if whole is not None:
        return whole + (get("short_term_borrowings") or 0.0)
    notes = get("notes_noncurrent")
    if notes is not None:
        return notes + (short or get("notes_current") or 0.0)
    return get("debt_combined") or short


def debt_is_known(debt: float, interest: float | None, assets: float | None) -> bool:
    """Whether the debt that was found could explain the interest paid.

    Some companies, such as Ford, only report their debt by division, and the SEC's data leaves that
    out.
    """
    if not interest or not assets or interest < _NOTABLE_INTEREST * assets:
        return True
    return interest <= _HIGHEST_RATE * debt


def _year(end: date, values: dict[str, float | None]) -> Year:
    """Fill gaps that follow from other figures. Many companies skip subtotals."""
    filled = {name: value for name, value in values.items() if name in _ITEMS}
    if filled["depreciation"] is None and values["_depreciation"] is not None:
        filled["depreciation"] = values["_depreciation"] + (values["_amortization"] or 0.0)
    if filled["operating_income"] is None:
        filled["operating_income"] = add(filled["pretax_income"], filled["interest_expense"] or 0.0)
    if filled["restructuring"] is None and values["_charges"] is not None:
        # Impairments are in there too, and would otherwise count twice.
        filled["restructuring"] = max(values["_charges"] - (filled["impairments"] or 0.0), 0.0)
    return Year(end=end, **filled)


def _value(company: Fundamentals, item: str, as_of: date) -> float:
    found = company.latest(item, as_of)
    return found.value if found else 0.0


def _working_capital(company: Fundamentals, as_of: date) -> float | None:
    """Return current assets less current liabilities, without cash and borrowings."""
    assets = company.latest("current_assets", as_of)
    liabilities = company.latest("current_liabilities", as_of)
    if assets is None or liabilities is None:
        return None
    cash = _value(company, "cash", as_of) + _value(company, "short_term_investments", as_of)
    borrowed = _value(company, "debt_current_total", as_of) or (
        _value(company, "debt_long_term_current", as_of)
        + _value(company, "short_term_borrowings", as_of)
    )
    return assets.value - cash - (liabilities.value - borrowed)


def ratio(top: float | None, bottom: float | None) -> float | None:
    """Divide, or return None if that has no useful meaning."""
    return top / bottom if top is not None and bottom is not None and bottom > 0 else None


def add(*values: float | None) -> float | None:
    """Add up, or return None if anything is missing."""
    known = [value for value in values if value is not None]
    return sum(known) if len(known) == len(values) else None


def changes(values: Sequence[float | None]) -> list[float]:
    """Return the growth between neighbouring values, leaving out gaps."""
    return [b / a - 1 for a, b in pairwise(values) if a is not None and b is not None and a > 0]
