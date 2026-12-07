"""Report contents, storage and the API that serves them."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tearsheet.analytics.activity import (
    closed_position_profits,
    measure_activity,
    ticker_profits,
)
from tearsheet.analytics.report import Benchmark, build_report, summary
from tearsheet.api.app import create_app
from tearsheet.config import Settings, get_settings
from tearsheet.engine.backtest import run_weights
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.reports import ReportStore
from tests.markets import make_market, random_market
from tests.test_factors import random_factors

FREE = BacktestConfig(initial_cash=1000, costs=Costs.zero())


@pytest.mark.parametrize("seed", range(3))
def test_ticker_profits_add_up_to_the_change_in_equity(seed: int) -> None:
    """Covers longs, shorts, splits, dividends, costs, missing prices and a delisting."""
    market = random_market(seed, first_bar=10)
    rng = np.random.default_rng(seed)
    for prices in (market.open, market.close):  # Gaps, including opens without closes.
        prices[rng.random(prices.shape) < 0.03] = np.nan
    market.close[250:, 0] = np.nan
    weights = rng.dirichlet(np.ones(4), 300) * rng.choice([-1, 1], (300, 4))
    config = BacktestConfig(initial_cash=1e6, costs=Costs(5, 2, 0.1, 0.005, 1.0))
    result = run_weights(weights, market, config, "weekly")
    total = ticker_profits(result, market).sum() - result.financing + result.interest
    assert total == pytest.approx(result.equity[-1] - 1e6)


def test_activity() -> None:
    # Buy 5 A at 100, sell at 120. Buy 5 B, still held at the end.
    close = [[100, 100], [100, 100], [120, 100], [120, 100], [120, 100]]
    weights = np.array([[0.5, 0], [0, 0.5], [np.nan, np.nan], [np.nan, np.nan], [np.nan, np.nan]])
    market = make_market(close)
    result = run_weights(weights, market, FREE, "on_change")
    profits = ticker_profits(result, market)
    assert profits.sum(axis=0).tolist() == pytest.approx([100, 0])
    activity = measure_activity(result, profits)
    assert (activity.trades, activity.closed_positions, activity.win_rate) == (3, 1, 1.0)
    traded = 500 + 600 + 550
    years = 4 / 365.25
    assert activity.turnover == pytest.approx(traded / 2 / result.equity.mean() / years)


def test_positions_end_only_when_fully_sold() -> None:
    positions = np.array([[0, 1, 2, 1, 0, 0, 3, 0, 4]], dtype=float).T
    profits = np.array([[0, 1, 1, 1, 1, 9, -5, -5, 7]], dtype=float).T
    assert closed_position_profits(positions, profits) == [4, -10]


def example(**changes: Any) -> tuple[dict[str, Any], pd.DataFrame]:  # noqa: ANN401
    market = random_market(1)
    result = run_weights(np.full((300, 4), 0.25), market, BacktestConfig(), "monthly")
    curve = pd.Series(market.last_close[:, 0], index=pd.DatetimeIndex(market.dates))
    factors = random_factors(4000)
    arguments: dict[str, Any] = {"benchmark": Benchmark("SPY", curve), "factors": factors} | changes
    return build_report("MyIdea", "code", result, market, **arguments), result.trades


def test_report_is_strict_json_and_consistent() -> None:
    report, trades = example()
    json.dumps(report, allow_nan=False)
    series = report["series"]
    assert len({len(values) for values in series.values()}) == 1
    assert series["benchmark"][0] == series["equity"][0] == 100_000
    growth = np.prod([1 + year["total"] for year in report["years"]])
    assert growth - 1 == pytest.approx(report["metrics"]["total_return"])
    assert report["attribution"]["days"] == 299
    assert report["recent_trades"][0]["date"] == trades["date"].iloc[-1].date().isoformat()
    assert len(report["recent_trades"]) == 50


def test_report_without_benchmark_or_factors() -> None:
    report, _ = example(benchmark=None, factors=None, notes=["careful"])
    assert report["benchmark"] is None
    assert report["attribution"] is None
    assert report["warnings"] == [
        "careful",
        "No factor data: the risk-free rate is taken as zero.",
    ]


def test_saved_reports_are_served(tmp_path: Path) -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(storage_dir=tmp_path)
    client = TestClient(app, base_url="http://localhost")
    assert client.get("/api/results").json() == []

    report, trades = example()
    report_id = ReportStore(tmp_path).save(report, summary(report), trades)
    (tmp_path / "reports" / f".{report_id}").mkdir()  # An interrupted save must not be listed.

    (listed,) = client.get("/api/results").json()
    assert (listed["id"], listed["name"]) == (report_id, "MyIdea")
    assert "my-idea" in report_id
    assert client.get(f"/api/reports/{report_id}").json() == report
    csv = client.get(f"/api/reports/{report_id}/trades.csv")
    assert len(csv.text.splitlines()) == len(trades) + 1


@pytest.mark.parametrize("bad", ["nope", "..%2F..%2Fcompanies", "20240101-000000-x-0000"])
def test_unknown_reports_are_not_found(tmp_path: Path, bad: str) -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(storage_dir=tmp_path)
    client = TestClient(app, base_url="http://localhost")
    assert client.get(f"/api/reports/{bad}").status_code == 404
