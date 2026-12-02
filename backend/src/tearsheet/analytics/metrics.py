"""Performance and risk metrics.

Rates, returns and ratios are fractions: 0.1 is 10%. A metric that is undefined, such as the
Sharpe ratio of a flat curve, is None rather than zero or infinity.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

TRADING_DAYS = 252
_TINY = 1e-12  # Below this, variation is rounding error.


@dataclass(frozen=True)
class Drawdown:
    """The worst fall from a peak. `recovered` is None if the peak was never regained."""

    depth: float
    peak: date
    trough: date
    recovered: date | None


@dataclass(frozen=True)
class Metrics:
    """Metrics for one equity curve."""

    total_return: float
    annual_return: float
    volatility: float
    sharpe: float | None
    sortino: float | None
    max_drawdown: Drawdown
    calmar: float | None


@dataclass(frozen=True)
class Relative:
    """How a curve moves with a benchmark."""

    beta: float | None
    correlation: float | None


def measure(curve: pd.Series, risk_free: pd.Series) -> Metrics:
    """Compute metrics for daily account values, given daily risk-free returns."""
    values = curve.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(curve.index)
    growth = values[-1] / values[0]
    years = (dates[-1] - dates[0]).days / 365.25
    annual = float(growth ** (1 / years) - 1) if years > 0 else 0.0

    returns = daily_returns(curve)
    excess = (returns - risk_free.reindex(returns.index)).to_numpy()
    mean = excess.mean() * TRADING_DAYS if len(excess) else 0.0
    spread = _annual_deviation(excess)
    # Sortino's denominator counts every day, with gains as zero.
    downside = float(np.sqrt(np.mean(np.minimum(excess, 0) ** 2) * TRADING_DAYS)) if years else 0.0

    worst = worst_drawdown(curve)
    return Metrics(
        total_return=float(growth - 1),
        annual_return=annual,
        volatility=_annual_deviation(returns.to_numpy()),
        sharpe=float(mean / spread) if spread > _TINY else None,
        sortino=float(mean / downside) if downside > _TINY else None,
        max_drawdown=worst,
        calmar=annual / -worst.depth if worst.depth < -_TINY else None,
    )


def daily_returns(curve: pd.Series) -> pd.Series:
    """Return daily returns. After an account is wiped out they are zero."""
    previous = curve.shift(1).iloc[1:]
    change = curve.iloc[1:] - previous
    return (change / previous.where(previous > 0)).fillna(0.0)


def drawdowns(curve: pd.Series) -> pd.Series:
    """Return the fall from the highest value so far, as zero or a negative fraction."""
    return curve / curve.cummax() - 1


def worst_drawdown(curve: pd.Series) -> Drawdown:
    """Find the deepest drawdown and its dates."""
    falls = drawdowns(curve).to_numpy()
    values = curve.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(curve.index)
    trough = int(falls.argmin())
    peak = int(values[: trough + 1].argmax())
    regained = np.flatnonzero(values[trough:] >= values[peak])
    return Drawdown(
        depth=float(falls[trough]),
        peak=dates[peak].date(),
        trough=dates[trough].date(),
        recovered=dates[trough + int(regained[0])].date() if regained.size else None,
    )


def compare(curve: pd.Series, benchmark: pd.Series, risk_free: pd.Series) -> Relative:
    """Measure beta and correlation of daily excess returns."""
    ours, theirs = daily_returns(curve), daily_returns(benchmark)
    rate = risk_free.reindex(ours.index)
    x, y = (theirs - rate).to_numpy(), (ours - rate).to_numpy()
    if len(x) < 2 or x.std() < _TINY or y.std() < _TINY:
        return Relative(None, None)
    covariance = np.cov(x, y)
    return Relative(
        beta=float(covariance[0, 1] / covariance[0, 0]),
        correlation=float(np.corrcoef(x, y)[0, 1]),
    )


def monthly_returns(curve: pd.Series) -> pd.Series:
    """Return calendar-month returns, indexed by month.

    The first month runs from the first value, so it can be a partial month.
    """
    ends = curve.groupby(pd.DatetimeIndex(curve.index).to_period("M")).last()
    starts = ends.shift(1)
    starts.iloc[0] = curve.iloc[0]
    return (ends / starts.where(starts > 0) - 1).fillna(0.0)


def yearly_returns(curve: pd.Series) -> pd.Series:
    """Return calendar-year returns, indexed by year. The first can be a partial year."""
    return (1 + monthly_returns(curve)).groupby(lambda month: month.year).prod() - 1


def _annual_deviation(returns: np.ndarray) -> float:
    return float(returns.std(ddof=1) * np.sqrt(TRADING_DAYS)) if len(returns) > 1 else 0.0
