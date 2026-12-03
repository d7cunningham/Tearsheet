"""The strategy report: everything the report page shows, as plain JSON data.

Reports are self-contained, so they can be displayed without rerunning anything.
"""

import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.activity import measure_activity, ticker_profits
from tearsheet.analytics.attribution import attribute
from tearsheet.analytics.metrics import (
    compare,
    daily_returns,
    drawdowns,
    measure,
    monthly_returns,
    yearly_returns,
)
from tearsheet.engine.market import Market
from tearsheet.engine.result import BacktestResult

SCHEMA = 1
RECENT_TRADES = 50


@dataclass(frozen=True)
class Benchmark:
    """A total return series to compare with."""

    ticker: str
    curve: pd.Series


def build_report(
    name: str,
    source: str,
    result: BacktestResult,
    market: Market,
    benchmark: Benchmark | None = None,
    factors: pd.DataFrame | None = None,
    notes: Iterable[str] = (),
) -> dict[str, Any]:
    """Build the report for one run.

    `factors` is indexed by date. Without it there is no attribution, and the risk-free rate
    is taken as zero.
    """
    curve = result.equity_curve
    index = pd.DatetimeIndex(curve.index)
    warnings = [*notes, *result.warnings]
    rate = risk_free_rate(factors, index)
    if factors is None:
        warnings.append("No factor data: the risk-free rate is taken as zero.")

    profits = ticker_profits(result, market)
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "name": name,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "start": index[0].date(),
        "end": index[-1].date(),
        "source": source,
        "universe": result.tickers,
        "settings": asdict(result.config),
        "warnings": warnings,
        "open_orders": result.open_orders,
        "metrics": asdict(measure(curve, rate)),
        "activity": asdict(measure_activity(result, profits)),
        "series": {
            "dates": [day.date() for day in index],
            "equity": rounded(curve),
            "drawdown": rounded(drawdowns(curve)),
        },
        "years": _years(curve, benchmark),
        "contributions": _contributions(result, profits),
        "recent_trades": _trades(result.trades.tail(RECENT_TRADES).iloc[::-1]),
        "benchmark": None,
        "attribution": None,
    }
    if benchmark is not None:
        scaled = benchmark.curve.reindex(index, method="ffill")
        scaled = scaled / scaled.iloc[0] * curve.iloc[0]
        report["benchmark"] = {
            "ticker": benchmark.ticker,
            "metrics": asdict(measure(scaled, rate)),
            **asdict(compare(curve, scaled, rate)),
        }
        report["series"]["benchmark"] = rounded(scaled)
        report["series"]["benchmark_drawdown"] = rounded(drawdowns(scaled))
    if factors is not None:
        found = attribute(daily_returns(curve), factors)
        report["attribution"] = asdict(found) if found else None
    clean: dict[str, Any] = to_json(report)
    return clean


def risk_free_rate(factors: pd.DataFrame | None, dates: pd.DatetimeIndex) -> pd.Series:
    """Return the risk-free return for each date, or zero without factor data.

    The library is published a month or two late, so the last known rate is carried forward.
    """
    if factors is None:
        return pd.Series(0.0, index=dates)
    return factors["risk_free"].reindex(dates, method="ffill").fillna(0.0)


def summary(report: dict[str, Any]) -> dict[str, Any]:
    """Return the few values shown in the list of reports."""
    keys = ("name", "created", "start", "end")
    metrics = report["metrics"]
    checks, later = report.get("robustness"), report.get("out_of_sample")
    walk = checks.get("walk_forward") if checks else None
    deflated = checks.get("deflated") if checks else None
    return {key: report[key] for key in keys} | {
        "total_return": metrics["total_return"],
        "annual_return": metrics["annual_return"],
        "sharpe": metrics["sharpe"],
        "max_drawdown": metrics["max_drawdown"]["depth"],
        "version": report.get("version"),
        "walk_forward_sharpe": walk["metrics"]["sharpe"] if walk else None,
        "deflated_probability": deflated["probability"] if deflated else None,
        "out_of_sample_sharpe": later["metrics"]["sharpe"] if later else None,
    }


def _years(curve: pd.Series, benchmark: Benchmark | None) -> list[dict[str, Any]]:
    monthly, yearly = monthly_returns(curve), yearly_returns(curve)
    theirs = None
    if benchmark is not None:
        aligned = benchmark.curve.reindex(curve.index, method="ffill")
        theirs = yearly_returns(aligned)
    return [
        {
            "year": year,
            "months": [monthly.get(pd.Period(year=year, month=m, freq="M")) for m in range(1, 13)],
            "total": total,
            "benchmark": None if theirs is None else theirs.get(year),
        }
        for year, total in zip(yearly.index.tolist(), yearly.tolist(), strict=True)
    ]


def _contributions(result: BacktestResult, profits: np.ndarray) -> list[dict[str, Any]]:
    totals = profits.sum(axis=0)
    held = (result.positions != 0).mean(axis=0)
    weights = np.abs(result.weights).mean(axis=0)
    rows = [
        {"ticker": t, "profit": float(totals[i]), "held": held[i], "weight": weights[i]}
        for i, t in enumerate(result.tickers)
        if totals[i] or held[i]
    ]
    return sorted(rows, key=lambda row: -row["profit"])


def _trades(trades: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = trades.to_dict("records")  # type: ignore[assignment]
    return rows


def rounded(values: pd.Series) -> list[float]:
    """Keep six significant digits, which is plenty for a chart and halves the file size."""
    return [float(f"{value:.6g}") for value in values]


def to_json(value: Any) -> Any:  # noqa: ANN401
    """Convert to plain JSON types, with None for anything that isn't a finite number."""
    if isinstance(value, dict):
        return {str(key): to_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, np.generic):
        return to_json(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value
