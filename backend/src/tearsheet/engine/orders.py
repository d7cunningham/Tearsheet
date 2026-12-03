"""Live use of a strategy: decide for new bars only, and account for orders already placed.

A backtest decides and trades in one pass. A forward test can't, because its past decisions are
on record and must not change. So the two halves are separate here, and share the backtest's
accounting. Deciding day by day gives exactly the same account as a backtest of those days.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from tearsheet.engine import kernel
from tearsheet.engine.backtest import (
    BacktestHistory,
    StrategyClass,
    build_result,
    check_weights,
    checked_signals,
    collect_orders,
    decision_bars,
    weight_decisions,
)
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market
from tearsheet.engine.result import BacktestResult
from tearsheet.engine.strategy import BarData, Portfolio, SignalStrategy


@dataclass(frozen=True)
class Order:
    """A target share of the account, or a number of shares to trade."""

    kind: Literal["weight", "shares"]
    value: float


@dataclass(frozen=True)
class Placed:
    """Orders decided on bar `bar` that fill on bar `due`, which may not have happened yet."""

    bar: int
    due: int
    orders: Mapping[str, Order]


def run_orders(placed: Sequence[Placed], market: Market, config: BacktestConfig) -> BacktestResult:
    """Work out the account that results from orders placed earlier.

    If several sets fill on one bar, the last order for a ticker counts, and share orders add up.
    """
    total, n = len(market.dates), len(market.tickers)
    column = {ticker: i for i, ticker in enumerate(market.tickers)}
    kinds, values = np.zeros((total, n), dtype=np.int8), np.zeros((total, n))
    for batch in placed:
        if batch.due >= total:
            continue
        for ticker, order in batch.orders.items():
            i = column[ticker]
            if order.kind == "weight":
                kinds[batch.due, i], values[batch.due, i] = kernel.WEIGHT, order.value
                continue
            # A share order placed before a split means post-split shares.
            shares = order.value * market.split[batch.bar + 1 : batch.due + 1, i].prod()
            if kinds[batch.due, i] == kernel.SHARES:
                shares += values[batch.due, i]
            kinds[batch.due, i], values[batch.due, i] = kernel.SHARES, shares

    bars, params = kernel.make_bars(market, config), kernel.make_params(config)
    position, last_price = np.zeros(n), np.full(n, np.nan)
    account = np.zeros(4)
    account[kernel.CASH] = config.initial_cash
    history = BacktestHistory.empty(total, n)
    for t in range(market.first_bar, total):
        kernel.step(
            t, bars, params, kinds[t], values[t], position, last_price, account,
            history.traded[t], history.fills[t], history.fees[t], history.events[t],
        )  # fmt: skip
        history.equity[t], history.cash[t] = account[kernel.EQUITY], account[kernel.CASH]
        history.positions[t] = position
    return build_result(market, config, history, account, {})


def decide(
    strategy: StrategyClass, market: Market, account: BacktestResult, since: int
) -> dict[int, dict[str, Order]]:
    """Return what a strategy orders on each bar from `since` on.

    `account` is the real one, from `run_orders`. The strategy still goes through earlier bars, so
    that anything it remembers is in place, but its answers there are ignored.
    """
    config, first, total = account.config, market.first_bar, len(market.dates)
    if issubclass(strategy, SignalStrategy):
        weights = checked_signals(strategy, market)
        targets, hold = check_weights(weights, market, config)
        chosen = weight_decisions(targets, hold, market, strategy.schedule)
        return {
            t: {
                ticker: Order("weight", float(targets[t, i]))
                for i, ticker in enumerate(market.tickers)
            }
            for t in range(max(first, since), total)
            if chosen[t]
        }

    decisions: dict[int, dict[str, Order]] = {}
    running = strategy()
    running.initialize()
    for t in np.flatnonzero(decision_bars(market.dates, strategy.schedule, first)):
        if t < first or account.equity[t - first] <= 0:
            continue
        portfolio = Portfolio(
            market.tickers,
            float(account.cash[t - first]),
            float(account.equity[t - first]),
            account.positions[t - first],
            market.last_close[t],
            config.max_leverage,
        )
        running.on_bar(BarData(market, int(t)), portfolio)
        orders = collect_orders(portfolio, 0, len(market.tickers))
        if t >= since and orders:
            decisions[int(t)] = {
                market.tickers[i]: Order(
                    "weight" if orders.kind[i] == kernel.WEIGHT else "shares",
                    float(orders.value[i]),
                )
                for i in np.flatnonzero(orders.kind)
            }
    return decisions
