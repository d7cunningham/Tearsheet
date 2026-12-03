"""Deciding day by day must give the same account as a backtest of those days."""

import numpy as np
import pandas as pd
import pytest

from tearsheet.engine.backtest import StrategyClass, run
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market
from tearsheet.engine.orders import Order, Placed, decide, run_orders
from tearsheet.engine.strategy import BarData, Portfolio, SignalData, SignalStrategy, Strategy
from tests.markets import make_market, random_market


class Momentum(Strategy):
    schedule = "weekly"

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        close = data.history("close", 11)
        best = (close.iloc[-1] / close.iloc[0]).nlargest(2).index
        portfolio.set_weights({ticker: 0.5 for ticker in best})


class Remembers(Strategy):
    """Depends on its own state, on the account, and places share orders."""

    def initialize(self) -> None:
        self.calls = 0

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        self.calls += 1
        if self.calls % 7 == 1:
            portfolio.order("A", portfolio.equity / 10 / data.current()["A"])
        elif self.calls % 7 == 5 and portfolio.positions.get("A"):
            portfolio.order("A", -portfolio.positions["A"] / 2)


class Trend(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        close = data.close
        return (close > close.rolling(10).mean()) / len(close.columns)


def day_by_day(strategy: StrategyClass, market: Market, config: BacktestConfig) -> np.ndarray:
    placed: list[Placed] = []
    for bars in range(market.first_bar + 1, len(market.dates) + 1):
        known = market.truncate(bars)
        account = run_orders(placed, known, config)
        for bar, orders in decide(strategy, known, account, bars - 1).items():
            placed.append(Placed(bar, bar + config.delay, orders))
    return run_orders(placed, market, config).equity


@pytest.mark.parametrize("strategy", [Momentum, Remembers, Trend])
@pytest.mark.parametrize("delay", [1, 2])
def test_same_account_as_a_backtest(strategy: StrategyClass, delay: int) -> None:
    market = random_market(3, bars=90, first_bar=12)
    config = BacktestConfig(delay=delay)
    expected = run(strategy, market, config).equity
    assert len(np.unique(expected)) > 50
    np.testing.assert_allclose(day_by_day(strategy, market, config), expected, rtol=1e-12)


def test_orders_that_share_a_bar_or_are_not_due_yet() -> None:
    market = make_market([[10.0, 10.0]] * 4, split={(2, 0): 2.0})
    buy = {"A": Order("shares", 10)}
    config = BacktestConfig()
    result = run_orders(
        [
            Placed(0, 3, buy),  # Entered before the 2-for-1 split.
            Placed(2, 3, buy),  # Entered after it.
            Placed(1, 3, {"B": Order("weight", 0.9)}),
            Placed(2, 3, {"B": Order("weight", 0.1)}),
            Placed(3, 4, buy),
        ],
        market,
        config,
    )
    assert result.positions[-1, 0] == pytest.approx(30)
    assert result.weights[-1, 1] == pytest.approx(0.1, abs=1e-4)
