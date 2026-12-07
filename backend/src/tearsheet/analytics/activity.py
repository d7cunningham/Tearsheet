"""Where the profit came from, and how much trading it took."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from tearsheet.engine.market import Market, Matrix
from tearsheet.engine.result import BacktestResult


@dataclass(frozen=True)
class Activity:
    """Trading statistics.

    Attributes:
        trades: Number of fills.
        turnover: Yearly value traded one way, as a multiple of average equity.
        costs: Spread, slippage, impact and commission, in dollars.
        financing: Interest and borrowing fees, in dollars.
        interest: Earned on idle cash, in dollars.
        exposure: Average of longs plus shorts, as a fraction of equity.
        closed_positions: Positions opened and fully closed.
        win_rate: Fraction of those that made money after costs and dividends.
    """

    trades: int
    turnover: float
    costs: float
    financing: float
    interest: float
    exposure: float
    closed_positions: int
    win_rate: float | None


def ticker_profits(result: BacktestResult, market: Market) -> Matrix:
    """Return each ticker's daily profit in dollars, after costs and including dividends.

    Summed over tickers, less financing and plus interest, this equals the change in equity.
    """
    first = market.first_bar
    previous_shares = np.zeros_like(result.positions)
    previous_shares[1:] = result.positions[:-1]
    close = np.nan_to_num(market.last_close[first:])
    value = result.positions * close
    previous_value = np.zeros_like(value)
    previous_value[1:] = value[:-1]

    spent = np.zeros_like(value)
    trades = result.trades
    if len(trades):
        rows = np.searchsorted(result.dates, trades["date"].to_numpy().astype(result.dates.dtype))
        columns = pd.Index(result.tickers).get_indexer(pd.Index(trades["ticker"]))
        cost = trades["shares"] * trades["price"] + trades["commission"]
        np.add.at(spent, (rows, columns), cost.to_numpy())
    dividends = previous_shares * market.split[first:] * market.dividend[first:]
    return np.asarray(value - previous_value - spent + dividends)


def closed_position_profits(positions: Matrix, profits: Matrix) -> list[float]:
    """Return the profit of each position, from first purchase until fully sold.

    Adding to or trimming a position doesn't end it, and positions still open are left out.
    """
    closed = []
    for column in range(positions.shape[1]):
        held = positions[:, column] != 0
        edges = np.flatnonzero(np.diff(np.concatenate([[False], held]).astype(int)))
        for start, stop in zip(edges[::2], edges[1::2], strict=False):
            closed.append(float(profits[start : stop + 1, column].sum()))
    return closed


def measure_activity(result: BacktestResult, profits: Matrix) -> Activity:
    """Summarise trading."""
    trades = result.trades
    traded = float((trades["shares"] * trades["price"]).abs().sum())
    years = (result.dates[-1] - result.dates[0]) / np.timedelta64(1, "D") / 365.25
    closed = closed_position_profits(result.positions, profits)
    return Activity(
        trades=len(trades),
        turnover=traded / 2 / float(result.equity.mean()) / years if years > 0 else 0.0,
        costs=float(trades["cost"].sum()),
        financing=result.financing,
        interest=result.interest,
        exposure=float(np.abs(result.weights).sum(axis=1).mean()),
        closed_positions=len(closed),
        win_rate=sum(profit > 0 for profit in closed) / len(closed) if closed else None,
    )
