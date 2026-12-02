"""Settings validation, saved files and headline numbers."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tearsheet.analytics.summary import summarise
from tearsheet.engine import serialize
from tearsheet.engine.backtest import run_weights
from tearsheet.engine.config import BacktestConfig, Costs
from tests.markets import make_market, random_market


@pytest.mark.parametrize(
    "changes",
    [
        {"initial_cash": 0},
        {"initial_cash": float("nan")},
        {"fill_at": "noon"},
        {"delay": 0},
        {"delay": 1.5},
        {"max_leverage": 0},
        {"delisting_recovery": 1.1},
    ],
)
def test_invalid_settings(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=next(iter(changes))):
        BacktestConfig(**changes)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [-1.0, float("nan"), float("inf")])
def test_invalid_costs(value: float) -> None:
    with pytest.raises(ValueError, match="spread_bps"):
        Costs(spread_bps=value)


def test_default_costs_are_not_free() -> None:
    assert Costs().spread_bps > 0
    assert Costs().slippage_bps > 0
    assert Costs().borrow_rate > 0


def test_market_round_trip(tmp_path: Path) -> None:
    market = replace(random_market(1, first_bar=7), extra={"score": np.ones((300, 4))})
    serialize.write_market(market, tmp_path / "m.npz")
    loaded = serialize.read_market(tmp_path / "m.npz")
    assert (loaded.tickers, loaded.first_bar) == (market.tickers, 7)
    np.testing.assert_array_equal(loaded.dates, market.dates)
    np.testing.assert_array_equal(loaded.close, market.close)
    np.testing.assert_array_equal(loaded.extra["score"], market.extra["score"])


@pytest.mark.parametrize("weight", [0.25, 0.0])
def test_result_round_trip(tmp_path: Path, weight: float) -> None:
    """Includes a run with no trades, where the trade table is empty."""
    config = BacktestConfig(costs=Costs(spread_bps=9), delay=2)
    result = run_weights(np.full((300, 4), weight), random_market(1), config)
    serialize.write_result(result, tmp_path / "r.npz")
    loaded = serialize.read_result(tmp_path / "r.npz", logs="hello")
    np.testing.assert_array_equal(loaded.equity, result.equity)
    np.testing.assert_array_equal(loaded.weights, result.weights)
    assert loaded.trades.to_dict("list") == result.trades.to_dict("list")
    assert (loaded.config, loaded.open_orders) == (config, result.open_orders)
    assert loaded.logs == "hello"


def test_saved_files_contain_no_pickles(tmp_path: Path) -> None:
    np.savez(tmp_path / "evil.npz", dates=np.array([{"a": 1}], dtype=object))
    with pytest.raises(ValueError, match="allow_pickle"):
        serialize.read_market(tmp_path / "evil.npz")


def test_summary() -> None:
    dates = pd.DatetimeIndex(["2020-01-01", "2021-01-01", "2022-01-01"])
    summary = summarise(pd.Series([100.0, 50.0, 121.0], index=dates))
    assert summary.total_return == pytest.approx(0.21)
    assert summary.annual_return == pytest.approx(0.1, abs=1e-3)
    assert summary.max_drawdown == pytest.approx(-0.5)


def test_summary_of_one_day() -> None:
    summary = summarise(pd.Series([100.0], index=pd.DatetimeIndex(["2020-01-01"])))
    assert (summary.total_return, summary.annual_return, summary.max_drawdown) == (0, 0, 0)


def test_returns_and_weights_describe_the_equity_curve() -> None:
    market = make_market(close=[[10], [10], [11]])
    config = BacktestConfig(initial_cash=1000, costs=Costs.zero())
    result = run_weights(np.full((3, 1), 0.5), market, config, "on_change")
    assert result.returns.tolist() == pytest.approx([0, 0.05])
    assert result.weights[:, 0].tolist() == pytest.approx([0, 0.5, 550 / 1050])
