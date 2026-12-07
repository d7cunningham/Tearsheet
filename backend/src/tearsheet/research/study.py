"""A test of the score on the past: did companies with a high score go on to do better?

Every month, all members of the S&P 500 at that time are scored with what was known then, and sorted
into fifths within their sector. Each fifth becomes a portfolio that the backtest engine trades like
any strategy, with the same delay and costs.
"""

from collections.abc import Callable, Mapping
from dataclasses import asdict
from itertools import pairwise
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.analytics.attribution import attribute, regress
from tearsheet.analytics.metrics import daily_returns, measure, monthly_returns
from tearsheet.analytics.report import rounded
from tearsheet.data.factors import risk_free_rate
from tearsheet.engine.backtest import decision_bars, run_weights
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market
from tearsheet.engine.result import BacktestResult
from tearsheet.research.score import COMPONENTS, EXPERIMENTAL, percentile_in, score, weights

FIFTHS = ("Top fifth", "Second fifth", "Middle fifth", "Fourth fifth", "Bottom fifth")
EVERYONE = "All scored"
_LEAST_COMPANIES = 20
_LEAST_MONTHS = 12

Floats = npt.NDArray[np.float64]


def decision_days(market: Market) -> npt.NDArray[np.intp]:
    """Return the bars on which portfolios are chosen: the first trading day of every month."""
    bars = np.flatnonzero(decision_bars(market.dates, "monthly", market.first_bar))
    return bars[bars >= market.first_bar]


def score_panel(panel: pd.DataFrame, weight: Mapping[str, float]) -> pd.DataFrame:
    """Score a panel, and return totals, standings and components."""
    found = score(panel, weight)
    return found.parts.assign(total=found.total, standing=found.standing)


def run_study(
    panel: pd.DataFrame,
    market: Market,
    benchmark: pd.Series | None,
    factors: pd.DataFrame | None,
    step: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    """Test the score on a panel of past measures and return the findings."""
    rate = risk_free_rate(factors, pd.DatetimeIndex(market.dates[market.first_bar :]))
    step("Scoring every month")
    base = score_panel(panel, weights())
    forward = _forward_returns(panel, market)

    groups, curves, results = [], {}, {}
    for number, name in enumerate((*FIFTHS, EVERYONE)):
        step(f"Backtesting portfolios ({number + 1} of {len(FIFTHS) + 1})")
        chosen = _fifth(base["standing"], number) if number < 5 else base["standing"].notna()
        result = trade(panel[chosen], market)
        curves[name], results[name] = result.equity_curve, result
        groups.append(_performance(name, result.equity_curve, rate, panel[chosen], result))
    if benchmark is not None:
        curve = benchmark.reindex(curves[EVERYONE].index, method="ffill")
        groups.append(_performance("SPY", curve, rate))

    step("Measuring the components")
    labels = {part.name: part.label for part in (*COMPONENTS, EXPERIMENTAL)}
    consumer = panel["consumer"].astype(bool)
    known = panel["attention_change"].notna()
    since = panel.loc[known, "day"].min() if known.any() else None
    attribution = (
        attribute(daily_returns(curves[FIFTHS[0]]), factors) if factors is not None else None
    )
    return {
        "start": market.dates[market.first_bar].item(),
        "end": market.dates[-1].item(),
        "months": int(panel["day"].nunique()),
        "groups": groups,
        "spread": _spread(curves[FIFTHS[0]], curves[FIFTHS[-1]]),
        "attribution": asdict(attribution) if attribution else None,
        "series": {
            "dates": [day.date() for day in curves[EVERYONE].index],
            "top": rounded(curves[FIFTHS[0]]),
            "bottom": rounded(curves[FIFTHS[-1]]),
            "all": rounded(curves[EVERYONE]),
        },
        "components": [
            {"name": name, "label": labels.get(name, "Whole score")}
            | _prediction(
                panel, base[name], forward, only=consumer if name == EXPERIMENTAL.name else None
            )
            for name in ("total", *labels)
        ],
        "variants": _variants(panel, market, base, forward, consumer, since, step),
    }


def _variants(
    panel: pd.DataFrame,
    market: Market,
    base: pd.DataFrame,
    forward: pd.Series,
    consumer: pd.Series,
    since: pd.Timestamp | None,
    step: Callable[[str], None],
) -> list[dict[str, Any]]:
    """Compare the score with versions that leave something out or add something."""

    def test(name: str, scored: pd.DataFrame, rows: pd.Series) -> dict[str, Any]:
        step(f"Testing variants: {name.lower()}")
        picked = panel[rows]
        standing = percentile_in(
            scored.loc[rows, ["total"]], picked["day"].astype(str) + picked["sector"]
        )["total"]
        top, bottom = (picked[_fifth(standing, n)] for n in (0, 4))
        found = _prediction(panel, scored["total"], forward, only=rows)
        if top["day"].nunique() < _LEAST_MONTHS or bottom["day"].nunique() < _LEAST_MONTHS:
            return {"name": name, "since": None, "spread": None} | found
        first = picked["day"].min()
        curves = [trade(side, market).equity_curve[first:] for side in (top, bottom)]
        return {
            "name": name,
            "since": first.date(),
            "spread": _spread(curves[0], curves[1]),
        } | found

    everyone = pd.Series(True, index=panel.index)
    rows = [
        test("All companies, score as published", base, everyone),
        test(
            "All companies, without filing tone",
            score_panel(panel, weights(without="tone")),
            everyone,
        ),
    ]
    if since is not None:
        chosen = consumer & (panel["day"] >= since)
        rows += [
            test("Consumer companies, score as published", base, chosen),
            test(
                "Consumer companies, with consumer attention",
                score_panel(panel, weights(attention=True)),
                chosen,
            ),
        ]
    return rows


def trade(chosen: pd.DataFrame, market: Market) -> BacktestResult:
    """Backtest holding the chosen companies in equal parts, changed on every day of the panel."""
    column = {ticker: i for i, ticker in enumerate(market.tickers)}
    row = {str(day): t for t, day in enumerate(market.dates)}
    targets = np.full(market.close.shape, np.nan)
    for bar in decision_days(market):
        targets[bar] = 0.0
    for day, rows in chosen.groupby("day"):
        bar = row[str(pd.Timestamp(str(day)).date())]
        targets[bar, [column[ticker] for ticker in rows["ticker"]]] = 1 / len(rows)
    return run_weights(targets, market, BacktestConfig(), "monthly")


def _fifth(standing: pd.Series, number: int) -> pd.Series:
    """Mark one fifth, where 0 is the best."""
    return (standing // 20).clip(upper=4) == 4 - number


def _performance(
    name: str,
    curve: pd.Series,
    rate: pd.Series,
    chosen: pd.DataFrame | None = None,
    result: BacktestResult | None = None,
) -> dict[str, Any]:
    found = measure(curve, rate)
    row: dict[str, Any] = {
        "name": name,
        "annual_return": found.annual_return,
        "volatility": found.volatility,
        "sharpe": found.sharpe,
        "max_drawdown": found.max_drawdown.depth,
        "companies": None,
        "turnover": None,
    }
    if chosen is not None and result is not None:
        row["companies"] = round(len(chosen) / max(1, chosen["day"].nunique()))
        traded = float((result.trades["shares"].abs() * result.trades["price"]).sum())
        years = (curve.index[-1] - curve.index[0]).days / 365.25
        row["turnover"] = traded / 2 / float(curve.mean()) / years if years else None
    return row


def _spread(top: pd.Series, bottom: pd.Series) -> dict[str, Any] | None:
    """Measure how much more the top earned each month, and how sure that is."""
    gaps = (monthly_returns(top) - monthly_returns(bottom)).to_numpy()
    return _mean_with_error(gaps, 12.0)


def _prediction(
    panel: pd.DataFrame, values: pd.Series, forward: pd.Series, only: pd.Series | None = None
) -> dict[str, Any]:
    """Correlate a ranking with the ranking of returns over the following month.

    Both are ranked within sectors, so that a sector doing well doesn't count. This is the
    information coefficient. For monthly stock returns, 0.03 is already respectable.
    """
    table = pd.DataFrame(
        {"day": panel["day"], "sector": panel["sector"], "value": values, "next": forward}
    )
    table = (table if only is None else table[only]).dropna()
    if table.empty:
        return {"correlation": None, "correlation_t": None, "months": 0}
    groups = table["day"].astype(str) + table["sector"]
    ranked = percentile_in(table[["value", "next"]], groups).assign(day=table["day"]).dropna()
    monthly = [
        float(np.corrcoef(rows["value"], rows["next"])[0, 1])
        for _, rows in ranked.groupby("day")
        if len(rows) >= _LEAST_COMPANIES and rows["value"].std() > 0 and rows["next"].std() > 0
    ]
    found = _mean_with_error(np.array(monthly), 1.0)
    return {
        "correlation": found["mean"] if found else None,
        "correlation_t": found["t_stat"] if found else None,
        "months": len(monthly),
    }


def _mean_with_error(values: Floats, scale: float) -> dict[str, float] | None:
    if len(values) < _LEAST_MONTHS or values.std() == 0:
        return None
    mean, error, _ = regress(values, np.ones((len(values), 1)))
    return {
        "mean": float(mean[0] * scale),
        "t_stat": float(mean[0] / error[0]),
        "positive": float((values > 0).mean()),
    }


def _forward_returns(panel: pd.DataFrame, market: Market) -> pd.Series:
    """Return what each company earned from the day after one decision to the day after the next.

    The last decision has no complete month after it, so it is left out.
    """
    bars = decision_days(market)
    index = market.last_close * market.return_factor
    column = {ticker: i for i, ticker in enumerate(market.tickers)}
    following = {}
    for bar, after in pairwise(bars):
        if after + 1 < len(market.dates):
            following[str(market.dates[bar])] = index[after + 1] / index[bar + 1] - 1
    found = [
        following[str(day)][column[ticker]] if str(day) in following else np.nan
        for day, ticker in zip(panel["day"].dt.date, panel["ticker"], strict=True)
    ]
    return pd.Series(found, index=panel.index, dtype=float)
