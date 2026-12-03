"""Run a strategy over a market."""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.engine import kernel
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.errors import LookAheadError, StrategyError
from tearsheet.engine.market import Market, Matrix
from tearsheet.engine.result import BacktestResult
from tearsheet.engine.strategy import (
    BarData,
    Portfolio,
    Schedule,
    SignalData,
    SignalStrategy,
    Strategy,
)

LOOKAHEAD_CHECKS = 6

StrategyClass = type[Strategy] | type[SignalStrategy]


def run(
    strategy: StrategyClass,
    market: Market,
    config: BacktestConfig | None = None,
) -> BacktestResult:
    """Backtest a strategy class."""
    return run_stages([(market.first_bar, strategy)], market, config)


def run_stages(
    stages: Sequence[tuple[int, StrategyClass]],
    market: Market,
    config: BacktestConfig | None = None,
) -> BacktestResult:
    """Backtest one account whose strategy is replaced at given bars.

    Each stage is (first bar, strategy), and takes over the positions it finds. Switching
    therefore costs what it would in reality. The stages must be variants of one strategy.
    """
    config = config or BacktestConfig()
    starts = [bar for bar, _ in stages]
    if not starts or starts[0] != market.first_bar or starts != sorted(set(starts)):
        raise StrategyError("Stages must start at the first bar and be in order")
    if starts[-1] >= len(market.dates):
        raise StrategyError("A stage starts after the data ends")

    signals = [strategy for _, strategy in stages if issubclass(strategy, SignalStrategy)]
    if not signals:
        events = [(bar, s) for bar, s in stages if issubclass(s, Strategy)]
        return _run_events(events, market, config)
    if len(signals) != len(stages):
        raise StrategyError("Stages must all be the same kind of strategy")
    computed = {strategy: checked_signals(strategy, market) for strategy in set(signals)}
    weights = computed[signals[0]].copy()
    for bar, strategy in zip(starts, signals, strict=True):
        weights[bar:] = computed[strategy][bar:]
    return run_weights(weights, market, config, signals[0].schedule, starts)


def decision_bars(
    dates: npt.NDArray[np.datetime64], schedule: Schedule, first: int
) -> npt.NDArray[np.bool_]:
    """Mark the bars on which a strategy decides.

    Periods are recognised by their **first** bar. The last trading day of a month can only be
    identified by looking at the next bar, which isn't available in live use.
    """
    if schedule in ("daily", "on_change"):
        return np.ones(len(dates), dtype=bool)
    if schedule not in ("weekly", "monthly"):
        raise StrategyError(f"Unknown schedule {schedule!r}")
    days = dates.astype("datetime64[D]")
    if schedule == "monthly":
        period = days.astype("datetime64[M]").astype(np.int64)
    else:
        period = (days.astype(np.int64) + 3) // 7  # Day 0 was a Thursday; weeks start Monday.
    decide = np.ones(len(dates), dtype=bool)
    decide[1:] = period[1:] != period[:-1]
    decide[first] = True
    return decide


# Signal strategies


def checked_signals(strategy: type[SignalStrategy], market: Market) -> Matrix:
    """Compute a strategy's weights and verify that none depend on the future.

    The strategy runs again on data cut off at several points. If a weight from before the cut
    changes, it was using information from after it.
    """
    weights = _signals(strategy, market)
    total = len(market.dates)
    # Always test removing just the last bar, which exposes any one-bar peek.
    cuts = np.linspace(market.first_bar + 1, total - 1, LOOKAHEAD_CHECKS).astype(int)
    for cut in sorted(set(cuts.tolist())):
        if not market.first_bar < cut < total:
            continue
        shortened = _signals(strategy, market.truncate(cut))
        rows = slice(market.first_bar, cut)
        same = np.isclose(weights[rows], shortened[rows], rtol=1e-7, atol=1e-9, equal_nan=True)
        if not same.all():
            bar = market.first_bar + int(np.argwhere(~same.all(axis=1))[0, 0])
            raise LookAheadError(
                f"Look-ahead bias: the weights for {_day(market, bar)} change when data after "
                f"{_day(market, cut - 1)} is removed. Common causes are shift(-1), centred "
                f"windows, and means or ranks taken over the whole history. Unseeded random "
                f"numbers also cause this."
            )
    return weights


def _signals(strategy: type[SignalStrategy], market: Market) -> Matrix:
    frame = strategy().signals(SignalData(market))
    if not isinstance(frame, pd.DataFrame):
        raise StrategyError("signals() must return a DataFrame")
    unknown = set(frame.columns) - set(market.tickers)
    if unknown:
        raise StrategyError(f"signals() returned unknown tickers: {sorted(map(str, unknown))}")
    dates = pd.DatetimeIndex(market.dates)
    if not frame.index.equals(dates):
        raise StrategyError("signals() must return one row per date, in the original order")
    aligned = frame.reindex(columns=list(market.tickers)).astype(float)
    return np.array(aligned.to_numpy(), dtype=np.float64, order="C")


def run_weights(
    weights: Matrix,
    market: Market,
    config: BacktestConfig,
    schedule: Schedule = "daily",
    also_decide: Sequence[int] = (),
) -> BacktestResult:
    """Backtest precomputed target weights, one row per bar.

    `also_decide` lists bars to trade on whatever the schedule says.

    This doesn't check how the weights were made. Use `run` with a `SignalStrategy` for that.
    """
    first, total = market.first_bar, len(market.dates)
    if weights.shape != market.close.shape:
        raise StrategyError("Weights must have one row per bar and one column per ticker")
    targets, hold = check_weights(weights, market, config)
    decide = weight_decisions(targets, hold, market, schedule, also_decide)
    shape = targets.shape
    equity, cash = np.zeros(total), np.zeros(total)
    positions, traded, fills, fees = (np.zeros(shape) for _ in range(4))
    events = np.zeros(shape, dtype=np.int8)
    account = kernel.simulate_weights(
        first, config.delay, targets, decide, kernel.make_bars(market, config),
        kernel.make_params(config), config.initial_cash, equity, cash, positions, traded, fills,
        fees, events,
    )  # fmt: skip

    open_orders = {
        ticker: _describe_weight(targets[t, i])
        for t in range(max(first, total - config.delay), total)
        if decide[t]
        for i, ticker in enumerate(market.tickers)
        if targets[t, i] or positions[-1, i]
    }
    history = BacktestHistory(equity, cash, positions, traded, fills, fees, events)
    return build_result(market, config, history, account, open_orders)


def check_weights(
    weights: Matrix, market: Market, config: BacktestConfig
) -> tuple[Matrix, npt.NDArray[np.bool_]]:
    """Return weights without gaps, and which bars leave the portfolio alone."""
    first = market.first_bar
    hold = np.isnan(weights).all(axis=1)
    targets = np.ascontiguousarray(np.nan_to_num(weights, nan=0.0, posinf=np.inf, neginf=-np.inf))
    gross = np.abs(targets).sum(axis=1)
    over = np.flatnonzero(~(gross[first:] <= config.max_leverage + 1e-9))
    if over.size:
        bar = first + int(over[0])
        raise StrategyError(
            f"Target weights on {_day(market, bar)} add up to {gross[bar]:.4f}, above "
            f"max_leverage {config.max_leverage}"
        )
    return targets, hold


def weight_decisions(
    targets: Matrix,
    hold: npt.NDArray[np.bool_],
    market: Market,
    schedule: Schedule,
    also_decide: Sequence[int] = (),
) -> npt.NDArray[np.bool_]:
    """Mark the bars on which target weights turn into orders."""
    first, total = market.first_bar, len(market.dates)
    decide = decision_bars(market.dates, schedule, first)
    decide[list(also_decide)] = True
    decide &= ~hold
    if schedule == "on_change":
        previous: npt.NDArray[np.float64] | None = None
        for t in range(first, total):
            if hold[t]:
                continue
            decide[t] = previous is None or not np.array_equal(targets[t], previous)
            previous = targets[t]
    return decide


# Event-driven strategies


@dataclass
class _Orders:
    due: int
    kind: npt.NDArray[np.int8]
    value: npt.NDArray[np.float64]


def _run_events(
    stages: Sequence[tuple[int, type[Strategy]]], market: Market, config: BacktestConfig
) -> BacktestResult:
    replacements = dict(stages)
    schedule = stages[0][1].schedule
    if schedule == "on_change":
        raise StrategyError("The 'on_change' schedule only applies to a SignalStrategy")
    first, total, n = market.first_bar, len(market.dates), len(market.tickers)
    bars, params = kernel.make_bars(market, config), kernel.make_params(config)
    decide = decision_bars(market.dates, schedule, first)
    decide[list(replacements)] = True

    position, last_price = np.zeros(n), np.full(n, np.nan)
    account = np.zeros(4)
    account[kernel.CASH] = config.initial_cash
    history = BacktestHistory.empty(total, n)
    nothing = _Orders(0, np.zeros(n, dtype=np.int8), np.zeros(n))
    queue: deque[_Orders] = deque()

    for t in range(first, total):
        if t in replacements:
            strategy = replacements[t]()
            strategy.initialize()
        for waiting in queue:  # A share order placed before a split means post-split shares.
            waiting.value[waiting.kind == kernel.SHARES] *= market.split[t][
                waiting.kind == kernel.SHARES
            ]
        orders = queue.popleft() if queue and queue[0].due == t else nothing
        kernel.step(
            t, bars, params, orders.kind, orders.value, position, last_price, account,
            history.traded[t], history.fills[t], history.fees[t], history.events[t],
        )  # fmt: skip
        history.equity[t], history.cash[t] = account[kernel.EQUITY], account[kernel.CASH]
        history.positions[t] = position
        if not decide[t] or account[kernel.RUINED]:
            continue
        portfolio = Portfolio(
            market.tickers,
            float(account[kernel.CASH]),
            float(account[kernel.EQUITY]),
            position,
            last_price,
            config.max_leverage,
        )
        strategy.on_bar(BarData(market, t), portfolio)
        placed = collect_orders(portfolio, t + config.delay, n)
        if placed:
            queue.append(placed)

    open_orders = {
        market.tickers[i]: (
            _describe_weight(orders.value[i])
            if orders.kind[i] == kernel.WEIGHT
            else f"{orders.value[i]:+g} shares"
        )
        for orders in queue
        for i in np.flatnonzero(orders.kind)
        if orders.value[i] or position[i]
    }
    return build_result(market, config, history, account, open_orders)


def collect_orders(portfolio: Portfolio, due: int, n: int) -> _Orders | None:
    if not portfolio._weights and not portfolio._shares:
        return None
    orders = _Orders(due, np.zeros(n, dtype=np.int8), np.zeros(n))
    for kind, requested in (
        (kernel.WEIGHT, portfolio._weights),
        (kernel.SHARES, portfolio._shares),
    ):
        for i, value in requested.items():
            orders.kind[i], orders.value[i] = kind, value
    return orders


# Results


@dataclass
class BacktestHistory:
    equity: npt.NDArray[np.float64]
    cash: npt.NDArray[np.float64]
    positions: Matrix
    traded: Matrix
    fills: Matrix
    fees: Matrix
    events: npt.NDArray[np.int8]

    @classmethod
    def empty(cls, total: int, n: int) -> "BacktestHistory":
        return cls(
            equity=np.zeros(total),
            cash=np.zeros(total),
            positions=np.zeros((total, n)),
            traded=np.zeros((total, n)),
            fills=np.zeros((total, n)),
            fees=np.zeros((total, n)),
            events=np.zeros((total, n), dtype=np.int8),
        )


def build_result(
    market: Market,
    config: BacktestConfig,
    history: BacktestHistory,
    account: npt.NDArray[np.float64],
    open_orders: dict[str, str],
) -> BacktestResult:
    first = market.first_bar
    bar, asset = np.nonzero(history.traded)
    shares, fill = history.traded[bar, asset], history.fills[bar, asset]
    fee, closed = history.fees[bar, asset], history.events[bar, asset] == 2
    reference = (market.open if config.fill_at == "open" else market.close)[bar, asset]
    trades = pd.DataFrame(
        {
            "date": market.dates[bar],
            "ticker": np.array(market.tickers, dtype=object)[asset],
            "shares": shares,
            "price": fill,
            "commission": fee,
            "cost": np.where(closed, 0.0, shares * (fill - reference) + fee),
            "reason": np.where(closed, "delisted", "order"),
        }
    )

    held = history.positions[first:]
    value = np.where(held != 0, held * np.nan_to_num(market.last_close[first:]), 0.0)
    equity = history.equity[first:]
    weights = value / np.where(equity > 0, equity, 1.0)[:, None]
    return BacktestResult(
        dates=market.dates[first:],
        tickers=market.tickers,
        equity=equity,
        cash=history.cash[first:],
        positions=held,
        weights=weights,
        trades=trades,
        financing=float(account[kernel.FINANCING]),
        config=config,
        warnings=tuple(_warnings(market, history, account)),
        open_orders=open_orders,
    )


def _warnings(
    market: Market, history: BacktestHistory, account: npt.NDArray[np.float64]
) -> list[str]:
    messages = []
    if account[kernel.RUINED]:
        bar = market.first_bar + int(np.argmax(history.equity[market.first_bar :] <= 0))
        messages.append(f"The account lost all its money on {_day(market, bar)}. Trading stopped.")
    for bar, i in np.argwhere(history.events == 2):
        messages.append(
            f"{market.tickers[i]} has no prices from {_day(market, bar)}. "
            f"Its position was closed at the last known price. If it still trades, update its data."
        )
    unfilled = (history.events == 1).sum(axis=0)
    for i in np.flatnonzero(unfilled):
        messages.append(
            f"{market.tickers[i]}: {unfilled[i]} order(s) dropped because there was no price."
        )
    return messages


def _describe_weight(weight: float) -> str:
    return f"move to {weight:.1%} of the account" if weight else "close the position"


def _day(market: Market, bar: int) -> str:
    return str(market.dates[bar].astype("datetime64[D]"))
