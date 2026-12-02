"""Run identical strategies in Tearsheet and backtrader, and compare results and speed.

Run from the project root with `make benchmark`. The data is random but seeded, so anyone can
reproduce it without downloading anything.

Every strategy places the same share orders at each close in both engines, filled at the next
open with a 0.1% commission. The daily account values must agree, or the script fails.
"""

import argparse
import platform
import statistics
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from tearsheet.engine.backtest import run
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.market import Market
from tearsheet.engine.strategy import BarData, Portfolio, SignalData, SignalStrategy, Strategy

with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)  # backtrader predates Python 3.12.
    import backtrader as bt

CASH = 1_000_000.0
COMMISSION = 0.001
INVESTED = 0.9  # Leaves cash for overnight moves, as backtrader rejects unaffordable orders.
CONFIG = BacktestConfig(
    initial_cash=CASH,
    costs=Costs(spread_bps=0, slippage_bps=0, borrow_rate=0, commission_rate=COMMISSION),
)


def make_prices(bars: int, tickers: int) -> dict[str, np.ndarray]:
    """Random daily prices with a small overnight gap."""
    rng = np.random.default_rng(42)
    close = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, (bars, tickers)), axis=0))
    open_ = close * np.exp(rng.normal(0, 0.003, close.shape))
    return {
        "open": open_,
        "high": np.maximum(open_, close) * 1.002,
        "low": np.minimum(open_, close) * 0.998,
        "close": close,
        "volume": np.full(close.shape, 1e6),
    }


def to_market(prices: dict[str, np.ndarray]) -> Market:
    shape = prices["close"].shape
    return Market(
        dates=np.busday_offset("2005-01-03", np.arange(shape[0])),
        tickers=tuple(f"T{i}" for i in range(shape[1])),
        dividend=np.zeros(shape),
        split=np.ones(shape),
        **prices,
    )


def to_feeds(prices: dict[str, np.ndarray]) -> list[pd.DataFrame]:
    bars, tickers = prices["close"].shape
    index = pd.DatetimeIndex(np.busday_offset("2005-01-03", np.arange(bars)))
    return [
        pd.DataFrame({name: values[:, i] for name, values in prices.items()}, index=index)
        for i in range(tickers)
    ]


# Strategy 1: hold one stock while its 50-day average is above its 200-day average.


class CrossoverEvent(Strategy):
    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        close = data.array("close", 200)[:, 0]
        held = portfolio.positions.get("T0", 0.0)
        if np.isnan(close[0]):
            return
        bullish = close[-50:].mean() > close.mean()
        if bullish and not held:
            portfolio.order("T0", INVESTED * portfolio.equity / close[-1])
        elif held and not bullish:
            portfolio.order("T0", -held)


class CrossoverSignal(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        close = data.close
        return INVESTED * (close.rolling(50).mean() > close.rolling(200).mean())


class CrossoverBacktrader(bt.Strategy):
    def __init__(self) -> None:
        self.fast = bt.indicators.SMA(self.data.close, period=50)
        self.slow = bt.indicators.SMA(self.data.close, period=200)
        self.values: list[float] = []

    def prenext(self) -> None:
        self.values.append(self.broker.getvalue())

    def next(self) -> None:
        self.values.append(self.broker.getvalue())
        bullish = self.fast[0] > self.slow[0]
        if bullish and not self.position:
            self.buy(size=INVESTED * self.broker.getvalue() / self.data.close[0])
        elif self.position and not bullish:
            self.sell(size=self.position.size)


# Strategy 2: every 21 days, hold the tenth of stocks with the best 252-day return.


class MomentumEvent(Strategy):
    def initialize(self) -> None:
        self.bar = -1

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        self.bar += 1
        if self.bar < 252 or self.bar % 21:
            return
        close = data.array("close", 253)
        count = len(data.tickers) // 10
        best = set(np.argsort(-close[-1] / close[0], kind="stable")[:count].tolist())
        held = portfolio.positions
        for i, ticker in enumerate(data.tickers):
            target = INVESTED * portfolio.equity / count / close[-1, i] if i in best else 0.0
            change = target - held.get(ticker, 0.0)
            if change:
                portfolio.order(ticker, change)


class MomentumBacktrader(bt.Strategy):
    def __init__(self) -> None:
        self.values: list[float] = []

    def next(self) -> None:
        equity = self.broker.getvalue()
        self.values.append(equity)
        bar = len(self) - 1
        if bar < 252 or bar % 21:
            return
        growth = np.array([data.close[0] / data.close[-252] for data in self.datas])
        count = len(self.datas) // 10
        best = set(np.argsort(-growth, kind="stable")[:count].tolist())
        changes = []
        for i, data in enumerate(self.datas):
            target = INVESTED * equity / count / data.close[0] if i in best else 0.0
            changes.append((target - self.getposition(data).size, data))
        # Sell first, so the cash is there for the purchases.
        for change, data in sorted(changes, key=lambda item: item[0]):
            if change < 0:
                self.sell(data=data, size=-change)
            elif change > 0:
                self.buy(data=data, size=change)


@dataclass
class Scenario:
    name: str
    bars: int
    tickers: int
    event: type[Strategy]
    backtrader: type[bt.Strategy]
    signal: type[SignalStrategy] | None = None


SCENARIOS = [
    Scenario(
        "Moving average crossover", 5040, 1, CrossoverEvent, CrossoverBacktrader, CrossoverSignal
    ),
    Scenario("Monthly momentum", 2520, 50, MomentumEvent, MomentumBacktrader),
    Scenario("Monthly momentum", 2520, 500, MomentumEvent, MomentumBacktrader),
]


def run_backtrader(strategy: type[bt.Strategy], feeds: list[pd.DataFrame]) -> np.ndarray:
    cerebro = bt.Cerebro(stdstats=False)
    for i, feed in enumerate(feeds):
        cerebro.adddata(bt.feeds.PandasData(dataname=feed), name=f"T{i}")
    cerebro.addstrategy(strategy)
    cerebro.broker.setcash(CASH)
    cerebro.broker.setcommission(commission=COMMISSION)
    return np.array(cerebro.run()[0].values)


def median_time(action: Callable[[], object], repeats: int) -> float:
    times = []
    for _ in range(repeats):
        began = time.perf_counter()
        action()
        times.append(time.perf_counter() - began)
    return statistics.median(times)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3, help="backtrader runs per scenario")
    repeats = parser.parse_args().repeats

    warm = make_prices(300, 2)
    began = time.perf_counter()
    run(MomentumEvent, to_market(warm), CONFIG)
    print(f"Python {platform.python_version()}, {platform.system()} {platform.machine()}")
    print(f"backtrader {bt.__version__}. Median of {repeats} runs, {3 * repeats} for Tearsheet.")
    print(f"First call, including loading compiled code: {time.perf_counter() - began:.2f}s\n")
    print("| Strategy | Stocks x days | backtrader | Tearsheet | Speed-up | Largest difference |")
    print("|---|---|---|---|---|---|")
    for s in SCENARIOS:
        prices = make_prices(s.bars, s.tickers)
        feeds = to_feeds(prices)
        theirs = run_backtrader(s.backtrader, feeds)
        ours = run(s.event, to_market(prices), CONFIG)
        gap = float(np.abs(ours.equity / theirs - 1).max())
        if gap > 1e-9 or ours.trades.empty:
            raise SystemExit(f"{s.name}: the engines disagree by up to {gap:.2e}")

        slow = median_time(lambda s=s, feeds=feeds: run_backtrader(s.backtrader, feeds), repeats)
        # A new Market each time, so that nothing it caches carries over between runs.
        styles = [("bar by bar", s.event)] + ([("all at once", s.signal)] if s.signal else [])
        for label, strategy in styles:
            fast = median_time(
                lambda strategy=strategy, prices=prices: run(strategy, to_market(prices), CONFIG),
                3 * repeats,
            )
            same = f"{gap:.0e}" if strategy is s.event else "sized differently"
            print(
                f"| {s.name}, {label} | {s.tickers} x {s.bars:,} | {slow:.2f}s "
                f"| {fast:.3f}s | {slow / fast:.0f}x | {same} |",
                flush=True,
            )


if __name__ == "__main__":
    main()
