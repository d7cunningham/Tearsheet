"""The price target: what a share should trade at in twelve months.

Three ways of valuing a company are averaged with fixed weights into a fair value in twelve months.
One that can't be used passes its weight to the others. A value as of today grows by the return that
investors require, less dividends, to become one in twelve months.

Prices rarely move all the way to such an estimate within a year, and the market may know something
that the model doesn't. So the target assumes that half of the gap closes. The gap is measured from
where the price would be if it only grew by the required return.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any

from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_fundamentals, load_splits
from tearsheet.engine.errors import EngineError
from tearsheet.research.financials import ratio
from tearsheet.research.measures import CompanyMeasures, PriceHistory

# Similar companies count least, because they are often a poor match.
HISTORY, PEERS, CASH_FLOW = 0.60, 0.15, 0.25

_YEARS = 5
_LEAST_MONTHS = 24
_SENSIBLE_YIELD = (0.01, 0.25)
_GROWTH_LIMITS = (-0.4, 0.5)
_LEAST_PEERS = 3
WIDE = 2.5
CLOSING = 0.5


@dataclass(frozen=True)
class Method:
    """One estimate of the fair value in twelve months."""

    name: str
    detail: str
    weight: float
    value: float


@dataclass(frozen=True)
class Target:
    """The target, and how it was reached."""

    price: float
    fair_value: float
    methods: list[Method]

    @property
    def low(self) -> float:
        """The lowest of the estimates."""
        return min(method.value for method in self.methods)

    @property
    def high(self) -> float:
        """The highest of the estimates."""
        return max(method.value for method in self.methods)


@dataclass(frozen=True)
class Inputs:
    """What the target is worked out from."""

    price: float
    dividend_yield: float
    cost_of_equity: float
    street: dict[str, Any] | None
    """The consensus on the company."""
    peers: Sequence[tuple[float, dict[str, Any] | None]]
    """The price of each similar company, and the consensus on it."""
    comps: dict[str, Any]
    cash_flow_value: float | None
    past_growth: float | None
    """Revenue growth in recent years, for when there are no forecasts."""


def set_target(
    inputs: Inputs, history: "OwnMultiples | None", finance: bool = False
) -> Target | None:
    """Combine whatever methods can be used, or return None if there are none."""
    ahead = 1 + inputs.cost_of_equity - inputs.dividend_yield
    found = [
        (HISTORY, _own_history(inputs, history)),
        (PEERS, _similar_companies(inputs, ahead, finance)),
        (CASH_FLOW, _cash_flow(inputs, ahead)),
    ]
    usable = [(weight, *method) for weight, method in found if method and method[2] > 0]
    whole = sum(weight for weight, *_ in usable)
    if not usable:
        return None
    methods = [Method(name, detail, w / whole, price) for w, name, detail, price in usable]
    fair = sum(method.weight * method.value for method in methods)
    expected = inputs.price * ahead
    return Target(expected + CLOSING * (fair - expected), fair, methods)


_Found = tuple[str, str, float]


def _cash_flow(inputs: Inputs, ahead: float) -> _Found | None:
    if inputs.cash_flow_value is None:
        return None
    detail = f"Base case of ${inputs.cash_flow_value:,.2f} today, a year on"
    return "Cash flow model", detail, inputs.cash_flow_value * ahead


def _own_history(inputs: Inputs, history: "OwnMultiples | None") -> _Found | None:
    """Value it at its usual multiple of next year's earnings or revenue."""
    if history is None:
        return None
    street = inputs.street or {}
    this_year, next_year = street.get("eps_this_year"), street.get("eps_next_year")
    if history.name == "P/E" and this_year and next_year and this_year > 0 and next_year > 0:
        growth, source = next_year / this_year - 1, "analysts expect"
    else:
        rows = {row["period"]: row for row in street.get("estimates", [])}
        forecast = rows.get("Next year", {}).get("revenue_growth")
        if forecast is not None:
            growth, source = forecast, "analysts expect of revenue"
        elif inputs.past_growth is not None:
            growth, source = inputs.past_growth, "of recent years"
        else:
            growth, source = 0.0, "assumed"
    low, high = _GROWTH_LIMITS
    growth = min(max(growth, low), high)
    shown = f"{growth:+.0%}".replace("-", "\N{MINUS SIGN}")
    detail = (
        f"{history.name} moves from {history.now:.1f}x to its {_YEARS}-year median of "
        f"{history.usual:.1f}x, with the growth {source} ({shown})"
    )
    return "Its own history", detail, inputs.price * history.usual / history.now * (1 + growth)


def _similar_companies(inputs: Inputs, ahead: float, finance: bool) -> _Found | None:
    """Value a company like its peers, on next year's earnings where those are known."""
    implied = {row["multiple"]: row["price"] for row in inputs.comps["implied"]}
    values: dict[str, float] = {}
    earnings = (inputs.street or {}).get("eps_next_year")
    multiples = [
        price / street["eps_next_year"]
        for price, street in inputs.peers
        if street and street["eps_next_year"] and street["eps_next_year"] > 0
    ]
    if earnings and earnings > 0 and len(multiples) >= _LEAST_PEERS:
        values[f"forward P/E of {median(multiples):.1f}x"] = median(multiples) * earnings
    elif "P/E" in implied:
        values["P/E"] = implied["P/E"]
    other = "P/B" if finance else "EV/EBITDA"
    if other in implied:
        values[other] = implied[other]
    values = {name: value for name, value in values.items() if value > 0}
    if not values and "P/S" in implied:
        values["P/S"] = implied["P/S"]
    if not values:
        return None
    detail = f"At their median {' and '.join(values)}, a year on"
    return "Similar companies", detail, sum(values.values()) / len(values) * ahead


@dataclass(frozen=True)
class OwnMultiples:
    """What the market has paid for this company, and pays now."""

    name: str
    now: float
    usual: float


def own_multiples(cache: Cache, ticker: str, today: date) -> OwnMultiples | None:
    """Compare today's P/E with the median of five years, or P/S if earnings say too little."""
    try:
        company = load_fundamentals(cache, ticker)
        prices = PriceHistory(cache, ticker, today)
    except (DataError, EngineError):
        return None
    measures = CompanyMeasures(prices, company, load_splits(cache, ticker))
    earnings: list[float | None] = []
    sales: list[float | None] = []
    for month in range(12 * _YEARS + 1):
        day = today - timedelta(days=round(month * 365.25 / 12))
        found = measures.on(day) or {}
        revenue = company.latest("revenue", day)
        earnings.append(found.get("earnings_yield"))
        sales.append(ratio(revenue.value if revenue else None, found.get("market_value")))
    low, high = _SENSIBLE_YIELD
    return _compare("P/E", earnings, low, high) or _compare("P/S", sales, 0.0, float("inf"))


def _compare(
    name: str, yields: Sequence[float | None], low: float, high: float
) -> OwnMultiples | None:
    """`yields` starts with today's. Each is the inverse of a multiple."""
    now = yields[0]
    known = [1 / value for value in yields if value is not None and value > 0]
    if now is None or not low < now < high or len(known) < _LEAST_MONTHS:
        return None
    return OwnMultiples(name, 1 / now, median(known))
