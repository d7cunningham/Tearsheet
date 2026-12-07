"""Compiled portfolio accounting.

`step` advances a portfolio by one bar. Both strategy styles go through it, so fills, costs
and corporate actions can't differ between them.

Positions are in as-traded shares and prices are as traded. Splits change the share count
and dividends arrive as cash, as they would in a real account.
"""

from typing import NamedTuple

import numpy as np
import numpy.typing as npt
from numba import njit

from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market, Matrix, Vector

Codes = npt.NDArray[np.int8]

# Order kinds
NONE, WEIGHT, SHARES = 0, 1, 2

# Slots in the account array
CASH, EQUITY, FINANCING, RUINED, INTEREST = 0, 1, 2, 3, 4

TRADING_DAYS = 252


class Bars(NamedTuple):
    """Market matrices in the form the compiled code needs."""

    fill: Matrix
    close: Matrix
    volume: Matrix
    dividend: Matrix
    split: Matrix
    last_valid: npt.NDArray[np.int64]
    cash_rate: Vector


class Params(NamedTuple):
    """Numeric settings in the form the compiled code needs."""

    cost_fraction: float
    impact: float
    commission_per_share: float
    commission_min: float
    commission_rate: float
    daily_borrow: float
    max_leverage: float
    whole_shares: bool
    delisting_recovery: float


def make_bars(market: Market, config: BacktestConfig) -> Bars:
    """Collect the matrices needed for a run."""
    priced = np.isfinite(market.close)
    last = len(market.dates) - 1 - np.argmax(priced[::-1], axis=0)
    cash_rate = np.zeros(len(market.dates))
    if config.cash_interest and market.cash_rate is not None:
        # The account opens on the first bar, so it hasn't earned anything there.
        cash_rate[market.first_bar + 1 :] = market.cash_rate[market.first_bar + 1 :]
    return Bars(
        fill=np.ascontiguousarray(market.open if config.fill_at == "open" else market.close),
        close=np.ascontiguousarray(market.close),
        volume=np.ascontiguousarray(market.volume),
        dividend=np.ascontiguousarray(market.dividend),
        split=np.ascontiguousarray(market.split),
        last_valid=np.where(priced.any(axis=0), last, -1).astype(np.int64),
        cash_rate=cash_rate,
    )


@njit(cache=True)
def open_account(initial_cash: float) -> Vector:
    """Return the account array at the start of a run."""
    account = np.zeros(5)
    account[CASH] = initial_cash
    return account


def make_params(config: BacktestConfig) -> Params:
    """Convert settings to fractions and daily rates."""
    costs = config.costs
    return Params(
        cost_fraction=(costs.spread_bps / 2 + costs.slippage_bps) / 10_000,
        impact=costs.impact,
        commission_per_share=costs.commission_per_share,
        commission_min=costs.commission_min,
        commission_rate=costs.commission_rate,
        daily_borrow=costs.borrow_rate / TRADING_DAYS,
        max_leverage=config.max_leverage,
        whole_shares=config.whole_shares,
        delisting_recovery=config.delisting_recovery,
    )


@njit(cache=True)
def _fill_price(shares: float, price: float, volume: float, p: Params) -> float:
    """Price after spread, slippage and impact: higher when buying, lower when selling."""
    fraction = p.cost_fraction
    if p.impact > 0:
        # With no reported volume, treat the order as the whole day's trading.
        share_of_day = abs(shares) / volume if volume > 0 else 1.0
        fraction += p.impact * np.sqrt(share_of_day)
    if shares > 0:
        return price * (1.0 + fraction)
    return price * max(0.0, 1.0 - fraction)


@njit(cache=True)
def _commission(shares: float, fill: float, p: Params) -> float:
    variable = abs(shares) * (p.commission_per_share + fill * p.commission_rate)
    return max(p.commission_min, variable)


@njit(cache=True)
def _order_size(position: float, target: float, scale: float, whole: bool) -> float:
    """Shares to trade when only `scale` of the risk-increasing part is allowed.

    Moving towards zero always happens in full. Moving away from zero is scaled.
    """
    if position * target <= 0:
        reduce, increase = -position, target
    elif abs(target) < abs(position):
        reduce, increase = target - position, 0.0
    else:
        reduce, increase = 0.0, target - position
    increase *= scale
    if whole:
        increase = np.trunc(increase)
    return reduce + increase


@njit(cache=True)
def _excess(
    scale: float, equity: float, position: Vector, target: Vector, marks: Vector,
    volume: Vector, p: Params,
) -> float:  # fmt: skip
    """Gross exposure above the leverage limit if orders were filled at `scale`."""
    gross = 0.0
    for i in range(len(position)):
        shares = _order_size(position[i], target[i], scale, p.whole_shares)
        if shares != 0.0:
            fill = _fill_price(shares, marks[i], volume[i], p)
            equity -= shares * (fill - marks[i]) + _commission(shares, fill, p)
        if position[i] + shares != 0.0:
            gross += abs(position[i] + shares) * marks[i]
    return gross - p.max_leverage * equity


@njit(cache=True)
def _affordable_scale(
    equity: float, position: Vector, target: Vector, marks: Vector, volume: Vector, p: Params
) -> float:
    """Largest fraction of risk-increasing orders that respects the leverage limit."""
    tolerance = 1e-9 * max(equity, 1.0)
    excess = _excess(1.0, equity, position, target, marks, volume, p)
    if excess <= tolerance:
        return 1.0
    increase = 0.0
    for i in range(len(position)):
        if target[i] != position[i]:
            grown = abs(target[i])
            if position[i] * target[i] > 0:
                grown = max(0.0, grown - abs(position[i]))
            increase += grown * marks[i]
    if increase <= 0.0:
        return 1.0
    # Costs are small next to trade size, so this converges in a few rounds.
    scale = 1.0
    for _ in range(30):
        scale = min(1.0, max(0.0, scale - excess / increase))
        excess = _excess(scale, equity, position, target, marks, volume, p)
        if abs(excess) <= tolerance:
            return scale
    for _ in range(60):
        if excess <= tolerance:
            return scale
        scale *= 0.9
        excess = _excess(scale, equity, position, target, marks, volume, p)
    return 0.0


@njit(cache=True)
def step(
    t: int, bars: Bars, p: Params, kind: Codes, value: Vector, position: Vector,
    last_price: Vector, account: Vector, traded: Vector, fills: Vector, fees: Vector,
    events: Codes,
) -> None:  # fmt: skip
    """Advance the portfolio through bar `t`, filling the orders due on it.

    `position`, `last_price` and `account` are updated in place. `traded`, `fills`, `fees` and
    `events` receive this bar's results. Events: 1 = order had no price to fill at,
    2 = position closed because its price history ended.
    """
    n = len(position)
    traded[:] = 0.0
    events[:] = 0
    if account[RUINED] > 0:
        return

    cash = account[CASH]
    if bars.cash_rate[t] != 0.0:
        # Money received for shares sold short is held as collateral and earns nothing.
        idle = cash
        for i in range(n):
            if position[i] < 0:
                idle += position[i] * last_price[i]
        interest = max(0.0, idle) * bars.cash_rate[t]
        cash += interest
        account[INTEREST] += interest
    for i in range(n):
        if bars.split[t, i] != 1.0:
            position[i] *= bars.split[t, i]
            last_price[i] /= bars.split[t, i]
        if position[i] == 0.0:
            continue
        cash += position[i] * bars.dividend[t, i]
        if t > bars.last_valid[i]:
            recovery = p.delisting_recovery if position[i] > 0 else 1.0
            traded[i], fills[i], fees[i] = -position[i], last_price[i] * recovery, 0.0
            cash += position[i] * last_price[i] * recovery
            position[i] = 0.0
            events[i] = 2

    has_orders = False
    for i in range(n):
        has_orders = has_orders or kind[i] != NONE
    if has_orders:
        marks = np.empty(n)
        equity = cash
        for i in range(n):
            price = bars.fill[t, i]
            marks[i] = price if np.isfinite(price) else last_price[i]
            if position[i] != 0.0:
                equity += position[i] * marks[i]
        if equity > 0:
            target = position.copy()
            for i in range(n):
                if kind[i] == NONE:
                    continue
                if kind[i] == WEIGHT and value[i] == 0.0 and position[i] == 0.0:
                    continue
                if not np.isfinite(bars.fill[t, i]) or t > bars.last_valid[i]:
                    if events[i] == 0:
                        events[i] = 1
                    continue
                if kind[i] == WEIGHT:
                    target[i] = value[i] * equity / marks[i]
                else:
                    target[i] = position[i] + value[i]
                if p.whole_shares:
                    target[i] = np.trunc(target[i])
            volume = bars.volume[t]
            scale = _affordable_scale(equity, position, target, marks, volume, p)
            for i in range(n):
                shares = _order_size(position[i], target[i], scale, p.whole_shares)
                # Ignore orders worth a fraction of a cent, which are rounding noise.
                if shares == 0.0 or (target[i] != 0.0 and abs(shares) * marks[i] < 1e-6):
                    continue
                fill = _fill_price(shares, marks[i], volume[i], p)
                fee = _commission(shares, fill, p)
                cash -= shares * fill + fee
                position[i] += shares
                traded[i], fills[i], fees[i] = shares, fill, fee

    equity = cash
    shorts = 0.0
    for i in range(n):
        if np.isfinite(bars.close[t, i]):
            last_price[i] = bars.close[t, i]
        if position[i] != 0.0:
            equity += position[i] * last_price[i]
            if position[i] < 0:
                shorts -= position[i] * last_price[i]
    financing = p.daily_borrow * (shorts + max(0.0, -cash))
    cash -= financing
    equity -= financing
    if equity <= 0:
        # Losses exceeded the account. Trading stops and equity stays at zero.
        position[:] = 0.0
        cash, equity = 0.0, 0.0
        account[RUINED] = 1.0
    account[CASH], account[EQUITY] = cash, equity
    account[FINANCING] += financing


@njit(cache=True)
def simulate_weights(
    first: int, delay: int, weights: Matrix, decide: npt.NDArray[np.bool_], bars: Bars,
    p: Params, initial_cash: float, equity: Vector, cash: Vector, positions: Matrix,
    traded: Matrix, fills: Matrix, fees: Matrix, events: npt.NDArray[np.int8],
) -> Vector:  # fmt: skip
    """Run a whole backtest from precomputed target weights.

    Row `s` of `weights` was decided at the close of bar `s` and fills on bar `s + delay`.
    Rows where `decide` is False place no orders.
    """
    n = weights.shape[1]
    position = np.zeros(n)
    last_price = np.full(n, np.nan)
    account = open_account(initial_cash)
    no_orders = np.zeros(n, dtype=np.int8)
    all_weights = np.ones(n, dtype=np.int8)
    for t in range(first, weights.shape[0]):
        s = t - delay
        due = s >= first and decide[s]
        step(
            t, bars, p, all_weights if due else no_orders, weights[max(s, 0)], position,
            last_price, account, traded[t], fills[t], fees[t], events[t],
        )  # fmt: skip
        equity[t], cash[t] = account[EQUITY], account[CASH]
        positions[t] = position
    return account
