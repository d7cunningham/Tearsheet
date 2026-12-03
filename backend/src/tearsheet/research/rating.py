"""The rating of a company report: Outperform, Peer Perform or Underperform.

Seven components are scored from 0 to 100 and averaged with fixed weights. 50 is what a typical
similar company would get, and the rating follows from the total. The weights are a judgement, set
before looking at any result. Tests on the past found none that are reliably better
(docs/decisions/0012-rating-simulations.md).
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_fundamentals, load_splits
from tearsheet.engine.errors import EngineError
from tearsheet.research.financials import Financials
from tearsheet.research.measures import CompanyMeasures, PriceHistory
from tearsheet.research.opinion import STREET, street_measures
from tearsheet.research.quality import Check
from tearsheet.research.reasons import debt_history, explain
from tearsheet.research.score import MEASURES, Format, percentile_in, score
from tearsheet.research.target import WIDE, Target

OUTPERFORM, PEER_PERFORM, UNDERPERFORM = "Outperform", "Peer Perform", "Underperform"
HIGH, LOW = 60.0, 40.0

VALUATION, ANALYSTS, NEWS = "valuation", "street", "news"


@dataclass(frozen=True)
class Part:
    """One component of the rating."""

    name: str
    label: str
    weight: float
    description: str


PARTS = (
    Part(VALUATION, "Valuation", 0.30, "Return to the price target against the return required"),
    Part("growth", "Growth", 0.15, "Revenue and profit against earlier years"),
    Part("quality", "Quality", 0.15, "Profit for the assets used, and whether it is cash"),
    Part("health", "Financial health", 0.10, "Debt, its direction and the cost of carrying it"),
    Part("momentum", "Momentum", 0.10, "Return over the past year, without the latest month"),
    Part(ANALYSTS, "Analysts", 0.10, "Ratings, price targets and changes in estimates"),
    Part(NEWS, "News sentiment", 0.10, "Recent headlines, read by AI"),
)

_STREET: tuple[tuple[str, str, str, Format, str], ...] = (
    ("rating", "Average rating", "low", "number", "From 1, strong buy, to 5, strong sell"),
    ("upside", "Upside to analysts' target", "high", "percent", "Average target against the price"),
    ("revision", "Change in estimates", "high", "percent",
     "Next year's earnings per share against 90 days ago, relative to the price"),
)  # fmt: skip

# Without at least this much of the weight, too little is known for a rating.
_LEAST_KNOWN = 0.6
POINTS_PER_RETURN = 200


def compare_with_peers(
    cache: Cache,
    tickers: Sequence[str],
    prices: Mapping[str, float],
    finance: bool,
    today: date,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, float | None]]:
    """Measure companies and rank them among each other. The first one is the subject.

    Returns every value, the percentiles, and the subject's score for each component.
    """
    rows = []
    for ticker in tickers:
        found: dict[str, float | None] = {}
        try:
            company = load_fundamentals(cache, ticker)
            history = PriceHistory(cache, ticker, today)
            found = CompanyMeasures(history, company, load_splits(cache, ticker)).on(today) or found
        except (DataError, EngineError):
            pass  # It just isn't compared.
        rows.append({measure.name: found.get(measure.name) for measure in MEASURES})
    table = pd.DataFrame(rows, dtype=float)
    ranked = score(table.assign(sector="peers", finance=finance), {"growth": 1.0})

    opinions = pd.DataFrame(
        [street_measures(cache.read_opinion(STREET, t), prices[t]) for t in tickers], dtype=float
    )
    better = opinions.assign(rating=-opinions["rating"])
    places = percentile_in(better, pd.Series("peers", index=better.index))
    parts = {name: _number(ranked.parts[name].iloc[0]) for name in
             ("growth", "quality", "health", "momentum")}  # fmt: skip
    own = places.iloc[0].dropna()
    parts[ANALYSTS] = float(own.mean()) if len(own) >= 2 else None
    return (
        pd.concat([table, opinions], axis=1),
        pd.concat([ranked.percentiles, places], axis=1),
        parts,
    )


def rate(
    cache: Cache,
    ticker: str,
    prices: Mapping[str, float],
    financials: Financials,
    checks: Sequence[Check],
    target: Target | None,
    cost_of_equity: float,
    dividend_yield: float,
    news: float | None,
    finance: bool,
    today: date,
) -> dict[str, Any]:
    """Rate a company against similar ones. `prices` starts with its own."""
    if target is None:
        return {"reason": "None of the ways to value the company can be used, so it has no target."}
    price = prices[ticker]
    expected = target.price / price - 1 + dividend_yield
    values, places, parts = compare_with_peers(cache, list(prices), prices, finance, today)
    parts[VALUATION] = float(
        np.clip(50 + POINTS_PER_RETURN * (expected - cost_of_equity), 0.0, 100.0)
    )
    parts[NEWS] = news
    known = {part.name: part.weight for part in PARTS if parts[part.name] is not None}
    whole = sum(known.values())
    if whole < _LEAST_KNOWN - 1e-9:
        return {"reason": "Too few similar companies have the figures that a rating needs."}
    total = sum(weight * (parts[name] or 0.0) for name, weight in known.items()) / whole
    rating, held_back = decide(total, expected, cost_of_equity)

    medians = values.iloc[1:].median()
    own = {name: _number(values[name].iloc[0]) for name in values}
    standing = {name: _number(places[name].iloc[0]) for name in places}
    figures = {m.name: own[m.name] for m in MEASURES}
    company = load_fundamentals(cache, ticker)
    good, bad = explain(
        figures,
        {name: standing[name] for name in figures},
        {name: _number(medians[name]) for name in figures},
        financials.years,
        debt_history(company, today) if financials.debt_known else [],
        checks,
    )
    shown = [
        asdict(m) for m in MEASURES
        if m.component in parts and m.component != VALUATION
        and m.applies in ("all", "finance" if finance else "others")
    ] + [
        {"name": name, "component": ANALYSTS, "label": label, "better": better, "format": form,
         "description": description}
        for name, label, better, form, description in _STREET
    ]  # fmt: skip
    return {
        "reason": None,
        "rating": rating,
        "score": total,
        "held_back": held_back,
        "target": target.price,
        "fair_value": target.fair_value,
        "low": target.low,
        "high": target.high,
        "wide": target.high > WIDE * target.low,
        "upside": target.price / price - 1,
        "expected_return": expected,
        "cost_of_equity": cost_of_equity,
        "methods": [asdict(method) for method in target.methods],
        "peers": len(prices) - 1,
        "components": [
            asdict(part)
            | {
                "score": parts[part.name],
                "weight": part.weight / whole if part.name in known else 0.0,
                "usual_weight": part.weight,
            }
            for part in PARTS
        ],
        "measures": [
            measure
            | {
                "value": own[measure["name"]],
                "median": _number(medians[measure["name"]]),
                "percentile": standing[measure["name"]],
            }
            for measure in shown
        ],
        "strengths": good,
        "weaknesses": bad,
    }


def decide(total: float, expected: float, cost_of_equity: float) -> tuple[str, str | None]:
    """Turn a score into a rating, and say why if the target holds it back.

    A rating that contradicts the price target would make no sense.
    """
    if total >= HIGH:
        if expected > 0:
            return OUTPERFORM, None
        return PEER_PERFORM, "Its score is high enough for Outperform, but its target isn't."
    if total <= LOW:
        if expected < cost_of_equity:
            return UNDERPERFORM, None
        return PEER_PERFORM, "Its score is low enough for Underperform, but its target is too high."
    return PEER_PERFORM, None


def _number(value: Any) -> float | None:  # noqa: ANN401
    return float(value) if value is not None and np.isfinite(value) else None
