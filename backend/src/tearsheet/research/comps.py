"""Multiples, and what those of similar companies would imply."""

from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from tearsheet.research.financials import Financials, changes, ratio


@dataclass(frozen=True)
class Multiples:
    """How the market prices a company. A multiple of a loss is None."""

    market_cap: float
    enterprise_value: float
    pe: float | None
    ev_ebitda: float | None
    ps: float | None
    pb: float | None
    fcf_yield: float | None
    growth: float | None
    """Growth in revenue over the last fiscal year."""
    operating_margin: float | None


@dataclass(frozen=True)
class Company:
    """One company at one price."""

    ticker: str
    name: str
    price: float
    financials: Financials

    def multiples(self) -> Multiples:
        """Work out its multiples over the trailing twelve months."""
        f, latest = self.financials, self.financials.latest
        cap = self.price * f.shares
        enterprise = cap + f.net_claims
        growth = changes([year.revenue for year in f.years[-2:]])
        free_cash = latest.free_cash_flow
        margin = ratio(latest.operating_income, latest.revenue)
        return Multiples(
            market_cap=cap,
            enterprise_value=enterprise,
            pe=ratio(cap, latest.net_income),
            ev_ebitda=(
                ratio(enterprise, latest.ebitda) if enterprise > 0 and f.debt_known else None
            ),
            ps=ratio(cap, latest.revenue),
            pb=ratio(cap, latest.equity),
            fcf_yield=free_cash / cap if free_cash is not None else None,
            growth=growth[-1] if growth else None,
            # Some banks only tag part of their revenue, which can be less than their income.
            operating_margin=margin if margin is not None and margin <= 1 else None,
        )


def _implied(financials: Financials) -> dict[str, tuple[str, Callable[[float], float | None]]]:
    """Return how to turn each peer multiple into a price for this company."""
    latest, claims, shares = financials.latest, financials.net_claims, financials.shares

    def equity(base: float | None) -> Callable[[float], float | None]:
        return lambda multiple: multiple * base / shares if base and base > 0 else None

    def enterprise(multiple: float) -> float | None:
        if not latest.ebitda or latest.ebitda <= 0 or not financials.debt_known:
            return None
        return (multiple * latest.ebitda - claims) / shares

    return {
        "pe": ("P/E", equity(latest.net_income)),
        "ev_ebitda": ("EV/EBITDA", enterprise),
        "ps": ("P/S", equity(latest.revenue)),
        "pb": ("P/B", equity(latest.equity)),
    }


def compare(company: Company, peers: Sequence[Company], finance: bool) -> dict[str, Any]:
    """Build the comparable companies table and the prices it implies.

    Debt is raw material to a bank or an insurer, so enterprise value and sales say little there,
    and book value takes their place.
    """
    used = ("pe", "pb") if finance else ("pe", "ev_ebitda", "ps")
    table = [(peer, peer.multiples()) for peer in peers]
    columns = ("pe", "ev_ebitda", "ps", "pb", "growth", "operating_margin")
    medians = {name: _middle([getattr(m, name) for _, m in table]) for name in columns}
    implied = []
    for key, (label, price) in _implied(company.financials).items():
        known = [v for v in (getattr(m, key) for _, m in table) if v is not None]
        if key not in used or len(known) < 3:
            continue
        low, middle, high = (price(float(q)) for q in np.percentile(known, [25, 50, 75]))
        if low is None or middle is None or high is None:
            continue
        implied.append(
            {
                "multiple": label,
                "peers": len(known),
                "median": float(np.median(known)),
                "own": getattr(company.multiples(), key),
                "low": low,
                "price": middle,
                "high": high,
            }
        )
    return {
        "used": used,
        "rows": [_row(peer, m) for peer, m in table],
        "own": _row(company, company.multiples()),
        "median": medians,
        "implied": implied,
    }


def _row(company: Company, multiples: Multiples) -> dict[str, Any]:
    return {"ticker": company.ticker, "name": company.name} | asdict(multiples)


def _middle(values: Sequence[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return float(np.median(known)) if known else None
