"""Validate a strategy: walk-forward, bootstrap and deflated Sharpe ratio.

Everything here uses only data from before the holdout.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.metrics import measure
from tearsheet.analytics.report import Benchmark, risk_free_rate, rounded, to_json
from tearsheet.analytics.validation import (
    Fold,
    Vector,
    best_variant,
    bootstrap,
    deflate,
    excess_returns,
    make_folds,
    sharpe,
    sharpe_stats,
)
from tearsheet.backtests import Prepared, Request, Workspace, load_benchmark, prepare
from tearsheet.data.errors import DataError
from tearsheet.engine.runner import Limits, run_strategy, run_variants
from tearsheet.research_log import result_version, version_key

SCHEMA = 1
MIN_DAYS = 252


@dataclass(frozen=True)
class WalkForward:
    """How much history to choose parameters on, and how long to trade them for."""

    train_months: int = 36
    test_months: int = 12


def run_validation(
    space: Workspace,
    request: Request,
    walk: WalkForward | None = None,
    limits: Limits | None = None,
) -> dict[str, Any]:
    """Run every check and return the validation report."""
    if request.holdout:
        raise DataError("Validation never uses the holdout")
    walk = walk or WalkForward()
    limits = limits or Limits(seconds=900)
    ready = prepare(space, request, limits)
    dates = pd.DatetimeIndex(ready.market.dates[ready.market.first_bar :])
    if len(dates) < MIN_DAYS:
        raise DataError(f"Validation needs at least {MIN_DAYS} trading days, found {len(dates)}")

    curves = run_variants(request.source, ready.market, request.config, limits)
    factors = space.cache.read_factors()
    rate = risk_free_rate(factors, dates)
    daily = rate.to_numpy()
    benchmark, missing = load_benchmark(
        space.cache, request.benchmark, pd.Series(curves[:, 0], index=dates)
    )
    notes = [*ready.notes, *missing]
    if factors is None:
        notes.append("No factor data: the risk-free rate is taken as zero.")

    variants = ready.info.variants
    stats = [sharpe_stats(excess_returns(curves[:, i], daily)) for i in range(len(variants))]
    keys = [version_key(request.source, v, request.config) for v in variants]
    space.log.record_trials(
        ready.info.name,
        {key: s.sharpe if s else None for key, s in zip(keys, stats, strict=True)},
    )

    chosen = pd.Series(curves[:, 0], index=dates)
    theirs = _aligned(benchmark, dates)
    report = {
        "schema": SCHEMA,
        "name": ready.info.name,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "start": dates[0].date(),
        "end": dates[-1].date(),
        "holdout_start": space.holdout_start,
        "source": request.source,
        "settings": asdict(request.config),
        "version": result_version(request.source, asdict(request.config)),
        "walk": asdict(walk),
        "warnings": notes,
        "benchmark": None
        if benchmark is None or theirs is None
        else {"ticker": benchmark.ticker, "metrics": asdict(measure(theirs, rate))},
        "metrics": asdict(measure(chosen, rate)),
        "variants": [
            {
                "parameters": v,
                "metrics": asdict(measure(pd.Series(curves[:, i], index=dates), rate)),
            }
            for i, v in enumerate(variants)
        ],
        "walk_forward": _walk_forward(request, ready, curves, dates, rate, theirs, walk, limits),
        "bootstrap": _bootstrap(chosen, daily, theirs),
        "deflated": None
        if stats[0] is None
        else asdict(deflate(stats[0], space.log.trials(ready.info.name))),
    }
    clean: dict[str, Any] = to_json(report)
    return clean


def summary(report: dict[str, Any]) -> dict[str, Any]:
    """Return the few values shown in the list of validations."""
    walk, deflated = report["walk_forward"], report["deflated"]
    return {key: report[key] for key in ("name", "created", "start", "end")} | {
        "annual_return": report["metrics"]["annual_return"],
        "sharpe": report["metrics"]["sharpe"],
        "max_drawdown": report["metrics"]["max_drawdown"]["depth"],
        "walk_forward_sharpe": walk["metrics"]["sharpe"] if walk else None,
        "deflated_probability": deflated["probability"] if deflated else None,
        "versions": len(report["variants"]),
        "version": report.get("version"),
    }


def _walk_forward(
    request: Request,
    ready: Prepared,
    curves: Vector,
    dates: pd.DatetimeIndex,
    rate: pd.Series,
    theirs: pd.Series | None,
    walk: WalkForward,
    limits: Limits,
) -> dict[str, Any] | None:
    """Trade one account that picks its parameters again at the start of every fold."""
    variants = ready.info.variants
    folds = make_folds(dates, walk.train_months, walk.test_months)
    if len(variants) < 2 or not folds:
        return None
    daily = rate.to_numpy()
    picks = [best_variant(curves[f.train : f.test], daily[f.train : f.test]) for f in folds]

    first = ready.market.first_bar
    market = replace(ready.market, first_bar=first + folds[0].test)
    stages = [(first + f.test, variants[i]) for f, i in zip(folds, picks, strict=True)]
    result = run_strategy(request.source, market, request.config, limits, stages)
    curve = result.equity_curve
    tested = pd.DatetimeIndex(curve.index)
    fixed = _rebased(pd.Series(curves[:, 0], index=dates), tested)
    ours = {"dates": [day.date() for day in tested], "equity": rounded(curve)}
    if theirs is not None:
        ours["benchmark"] = rounded(_rebased(theirs, tested) * curve.iloc[0])
    return {
        "metrics": asdict(measure(curve, rate)),
        "default_metrics": asdict(measure(fixed, rate)),
        "benchmark_metrics": None
        if theirs is None
        else asdict(measure(_rebased(theirs, tested), rate)),
        "folds": _fold_rows(folds, picks, ready, curves, curve.to_numpy(), dates, daily),
        "series": ours,
    }


def _fold_rows(
    folds: Sequence[Fold],
    picks: Sequence[int],
    ready: Prepared,
    curves: Vector,
    equity: Vector,
    dates: pd.DatetimeIndex,
    rate: Vector,
) -> list[dict[str, Any]]:
    offset = folds[0].test
    rows = []
    for fold, pick in zip(folds, picks, strict=True):
        traded = equity[fold.test - offset : fold.end - offset + 1]
        rows.append(
            {
                "train_start": dates[fold.train].date(),
                "train_end": dates[fold.test - 1].date(),
                "test_start": dates[fold.test].date(),
                "test_end": dates[fold.end].date(),
                "parameters": ready.info.variants[pick],
                "train_sharpe": sharpe(
                    curves[fold.train : fold.test, pick], rate[fold.train : fold.test]
                ),
                "test_sharpe": sharpe(traded, rate[fold.test : fold.end + 1]),
                "test_return": traded[-1] / traded[0] - 1 if traded[0] > 0 else 0.0,
            }
        )
    return rows


def _bootstrap(curve: pd.Series, rate: Vector, theirs: pd.Series | None) -> dict[str, Any]:
    nothing = np.zeros(len(rate))
    benchmark = None if theirs is None else excess_returns(theirs.to_numpy(), nothing)
    result = bootstrap(excess_returns(curve.to_numpy(), nothing), rate[1:], benchmark)
    found = asdict(result)
    points = list(found.pop("points"))
    bands = np.array(found.pop("bands")) * curve.iloc[0]
    shown = curve.iloc[points]
    return found | {
        "series": {
            "dates": [day.date() for day in pd.DatetimeIndex(shown.index)],
            "actual": rounded(shown),
            "low": rounded(pd.Series(bands[:, 0])),
            "middle": rounded(pd.Series(bands[:, 2])),
            "high": rounded(pd.Series(bands[:, 4])),
        }
    }


def _aligned(benchmark: Benchmark | None, dates: pd.DatetimeIndex) -> pd.Series | None:
    return None if benchmark is None else benchmark.curve.reindex(dates, method="ffill")


def _rebased(curve: pd.Series, dates: pd.DatetimeIndex) -> pd.Series:
    part = curve.reindex(dates)
    return part / float(part.iloc[0])
