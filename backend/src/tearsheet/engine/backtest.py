"""Run a strategy over a market."""

from collections import deque
from collections.abc import Iterator, Sequence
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
LARGE_ORDER = 0.05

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

    The strategy runs again with a different future at several points: none at all, and one in
    which prices and volumes suddenly jump. If a weight from before the change is different, it was
    using information from after it. The jumps expose peeking that only matters on unusual days,
    such as selling before a crash, which a plain cut almost always misses.
    """
    weights = _signals(strategy, market)
    total = len(market.dates)
    # Always test removing just the last bar, which exposes any one-bar peek.
    cuts = np.linspace(market.first_bar + 1, total - 1, LOOKAHEAD_CHECKS).astype(int)
    for cut in sorted(set(cuts.tolist())):
        if not market.first_bar < cut < total:
            continue
        rows = slice(market.first_bar, cut)
        for future in _other_futures(market, cut):
            other = _signals(strategy, future)
            same = np.isclose(weights[rows], other[rows], rtol=1e-7, atol=1e-9, equal_nan=True)
            if same.all():
                continue
            bar = market.first_bar + int(np.argwhere(~same.all(axis=1))[0, 0])
            raise LookAheadError(
                f"Look-ahead bias: the weights for {_day(market, bar)} depend on data from after "
                f"{_day(market, cut - 1)}. Common causes are shift(-1), centred windows, and "
                f"means or ranks taken over the whole history. Unseeded random numbers also "
                f"cause this."
            )
    return weights


def _other_futures(market: Market, cut: int) -> Iterator[Market]:
    yield market.truncate(cut)
    jumps = np.where(np.arange(len(market.tickers)) % 2 == 0, 2.0, 0.5)
    yield market.shocked(cut, jumps)
    yield market.shocked(cut, 1 / jumps)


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
    account = kernel.open_account(config.initial_cash)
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
        interest=float(account[kernel.INTEREST]),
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
    return messages + _large_orders(market, history) + _odd_prices(market, history)


def _large_orders(market: Market, history: BacktestHistory) -> list[str]:
    """Point out orders that could hardly have been filled at the price they got."""
    ordered = (history.traded != 0) & (history.events == 0)
    volume = np.nan_to_num(market.volume)
    share = np.abs(history.traded) / np.where(volume > 0, volume, np.inf)
    large = ordered & ((share > LARGE_ORDER) | (volume <= 0))
    if not large.any():
        return []
    names = [market.tickers[i] for i in np.flatnonzero(large.any(axis=0))]
    return [
        f"{large.sum()} of {ordered.sum()} orders were for more than {LARGE_ORDER:.0%} of the "
        f"shares traded that day ({_listed(names)}). Orders that large move the price, so the "
        f"real result would have been worse. Use less cash or higher costs."
    ]


def _odd_prices(market: Market, history: BacktestHistory) -> list[str]:
    """Point out price moves during a position that look like mistakes in the data."""
    before = np.full_like(market.close, np.nan)
    before[1:] = market.last_close[:-1] / market.split[1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        growth = (market.close + market.dividend) / before
        after = np.full_like(growth, np.nan)
        after[:-1] = growth[1:]
        reverses = (np.abs(growth - 1) > 0.4) & (np.abs(growth * after - 1) < 0.1)
        odd = (growth > 3) | (growth < 0.25) | reverses
    held = np.zeros_like(odd)
    held[1:] = history.positions[:-1] != 0
    return [
        f"{market.tickers[i]}'s price changed by {growth[bar, i] - 1:+.0%} on {_day(market, bar)}"
        f"{' and went back the next day' if reverses[bar, i] else ''}, while it was held. Check "
        f"that this isn't a mistake in the price data."
        for bar, i in np.argwhere(odd & held)[:5]
    ]


def _listed(names: Sequence[str]) -> str:
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


def _describe_weight(weight: float) -> str:
    return f"move to {weight:.1%} of the account" if weight else "close the position"


def _day(market: Market, bar: int) -> str:
    return str(market.dates[bar].astype("datetime64[D]"))
