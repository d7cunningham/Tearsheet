"""The API strategies use, and the checks on what they return."""

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tearsheet.engine.backtest import run, run_weights
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import StrategyError
from tearsheet.engine.strategy import BarData, Portfolio, SignalData, SignalStrategy, Strategy
from tests.markets import make_market

FREE = BacktestConfig(initial_cash=1000, costs=Costs.zero())


def portfolio(**changes: Any) -> Portfolio:  # noqa: ANN401
    """$1,000 account holding 5 A at $100 and $500 cash."""
    values: dict[str, Any] = {
        "tickers": ("A", "B"), "cash": 500.0, "equity": 1000.0,
        "positions": np.array([5.0, 0.0]), "prices": np.array([100.0, 20.0]), "max_leverage": 1.0,
    }  # fmt: skip
    return Portfolio(**(values | changes))


def test_portfolio_shows_the_account() -> None:
    account = portfolio()
    assert (account.cash, account.equity) == (500, 1000)
    assert account.positions == {"A": 5}
    assert account.weights == {"A": 0.5}


def test_set_weight_leaves_other_positions_alone() -> None:
    class AddB(Strategy):
        def initialize(self) -> None:
            self.day = 0

        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            self.day += 1
            if self.day == 1:
                portfolio.set_weight("A", 0.5)
            elif self.day == 2:
                portfolio.set_weight("B", 0.5)
            elif self.day == 3:
                portfolio.close("A")

    result = run(AddB, make_market(close=[[100, 20]] * 4), FREE)
    assert result.positions.tolist() == [[0, 0], [5, 0], [5, 25], [0, 25]]


def test_set_weights_sells_what_is_not_mentioned() -> None:
    class Switch(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            portfolio.set_weights({"B": 1.0} if portfolio.positions else {"A": 1.0})

    result = run(Switch, make_market(close=[[100, 20]] * 3), FREE)
    assert result.positions.tolist() == [[0, 0], [10, 0], [0, 50]]


def test_set_weights_replaces_earlier_orders() -> None:
    class ChangesMind(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            portfolio.order("A", 3)
            portfolio.set_weights({"B": 0.5})

    result = run(ChangesMind, make_market(close=[[100, 20]] * 2), FREE)
    assert result.positions[-1].tolist() == [0, 25]


def test_share_orders_add_up() -> None:
    class Twice(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            portfolio.order("A", 3)
            portfolio.order("A", -1)

    result = run(Twice, make_market(close=[[100]] * 2), FREE)
    assert result.positions[-1, 0] == 2


@pytest.mark.parametrize(
    ("action", "message"),
    [
        (lambda p: p.order("Z", 1), "not in the strategy's universe"),
        (lambda p: p.order("A", float("inf")), "not a finite number"),
        (lambda p: (p.set_weight("A", 0.5), p.order("A", 1)), "already has a target weight"),
        (lambda p: (p.set_weight("A", 0.7), p.set_weight("B", 0.7)), "above max_leverage"),
        (lambda p: p.set_weights({"A": 0.7, "B": -0.7}), "above max_leverage"),
    ],
)
def test_invalid_orders(action: Callable[[Portfolio], object], message: str) -> None:
    with pytest.raises(StrategyError, match=message):
        action(portfolio())


def test_a_solver_rounding_error_is_not_leverage() -> None:
    account = portfolio()
    account.set_weights({"A": 0.5, "B": 0.5000004})
    with pytest.raises(StrategyError, match="above max_leverage"):
        account.set_weights({"A": 0.5, "B": 0.5001})


def test_bar_data_views() -> None:
    score = np.array([[1.0, 2.0], [3.0, np.nan]])
    data = BarData(make_market(close=[[10, 20], [11, 21]], extra={"score": score}), 1)
    assert data.date == pd.Timestamp("2024-01-02")
    assert data.tickers == ("A", "B")
    assert data.current().to_dict() == {"A": 11, "B": 21}
    assert data.history("score", 2)["A"].tolist() == [1, 3]
    assert np.isnan(data.current("score")["B"])
    padded = data.array("close", 4)
    assert np.isnan(padded[:2]).all()
    assert data.history("close", 4).shape == (2, 2)
    with pytest.raises(StrategyError, match="at least 1"):
        data.array("close", 0)


def test_on_bar_must_be_written() -> None:
    with pytest.raises(NotImplementedError):
        run(type("Empty", (Strategy,), {}), make_market(close=[[1]]), FREE)


def signals(make: Callable[[SignalData], Any], schedule: str = "on_change") -> type[SignalStrategy]:
    """Build a signal strategy from a function."""
    return type(
        "Made", (SignalStrategy,), {"signals": lambda _, data: make(data), "schedule": schedule}
    )


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda d: d.close.to_numpy(), "must return a DataFrame"),
        (lambda d: d.close.iloc[1:] * 0, "one row per date"),
        (lambda d: (d.close * 0).assign(Z=1), "unknown tickers"),
        (lambda d: d.close * 0 + 0.9, "above max_leverage"),
        (lambda d: d.close * 0 + np.inf, "above max_leverage"),
    ],
)
def test_invalid_signals(make: Callable[[SignalData], Any], message: str) -> None:
    with pytest.raises(StrategyError, match=message):
        run(signals(make), make_market(close=[[10, 20]] * 5), FREE)


def test_missing_signal_columns_mean_zero() -> None:
    result = run(signals(lambda d: d.close[["A"]] * 0 + 1), make_market([[10, 20]] * 3), FREE)
    assert result.positions[-1].tolist() == [100, 0]


def test_blank_rows_hold_the_portfolio() -> None:
    # Buy on the first bar, then say nothing. The position must drift, not be sold.
    weights = np.array([[1.0], [np.nan], [np.nan], [np.nan]])
    for schedule in ("daily", "on_change"):
        result = run_weights(weights, make_market([[10], [10], [20], [30]]), FREE, schedule)
        assert result.equity[-1] == pytest.approx(3000)
        assert len(result.trades) == 1


def test_on_change_trades_only_when_weights_change() -> None:
    close = [[10, 10], [10, 10], [20, 10], [40, 10], [40, 10]]
    weights = np.full((5, 2), 0.5)
    drifting = run_weights(weights, make_market(close), FREE, "on_change")
    daily = run_weights(weights, make_market(close), FREE, "daily")
    assert len(drifting.trades) == 2
    assert len(daily.trades) > 2
    assert drifting.equity[-1] == pytest.approx(500 * 4 + 500)


def test_unknown_schedule() -> None:
    with pytest.raises(StrategyError, match="Unknown schedule"):
        run(signals(lambda d: d.close * 0, "hourly"), make_market([[10]] * 3), FREE)


def test_on_change_needs_a_signal_strategy() -> None:
    with pytest.raises(StrategyError, match="only applies to a SignalStrategy"):
        run(type("S", (Strategy,), {"schedule": "on_change"}), make_market([[10]] * 3), FREE)


def test_wrongly_shaped_weights() -> None:
    with pytest.raises(StrategyError, match="one row per bar"):
        run_weights(np.ones((2, 1)), make_market([[10]] * 3), FREE)


def test_last_day_signal_is_reported_as_an_open_order() -> None:
    weights = np.array([[0.0], [0.0], [1.0]])
    result = run_weights(weights, make_market([[10]] * 3), FREE, "on_change")
    assert result.open_orders == {"A": "move to 100.0% of the account"}
