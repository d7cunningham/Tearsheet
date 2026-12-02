"""Statistics for judging whether a backtest result is likely to be real.

- Walk-forward: choose parameters on past data, trade them on the next stretch, repeat.
- Bootstrap: reshuffle history to see the range of outcomes the same strategy could have had.
- Deflated Sharpe ratio: allow for how many versions were tried before this one.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.analytics.metrics import TRADING_DAYS

Vector = npt.NDArray[np.float64]

_EULER = 0.5772156649015329
_NORMAL = NormalDist()
_TINY = 1e-12


# Walk-forward


@dataclass(frozen=True)
class Fold:
    """One step: train on bars `train` to `test`, then trade from `test` until `end`.

    Positions in the list of dates. The training data stops the day before `test`. The test
    includes `end`, which is also where the next fold starts trading.
    """

    train: int
    test: int
    end: int


def make_folds(dates: pd.DatetimeIndex, train_months: int, test_months: int) -> list[Fold]:
    """Split a history into rolling folds.

    A leftover shorter than half a test period is added to the last fold. Returns nothing if
    there isn't enough history.
    """
    if train_months < 1 or test_months < 1:
        raise ValueError("Training and test periods must be at least one month")
    last = len(dates) - 1
    starts = []
    month = train_months
    while True:
        begins = dates[0] + pd.DateOffset(months=month)
        half = begins + pd.DateOffset(days=int(test_months * 365.25 / 24))
        if half > dates[-1]:
            break
        starts.append(int(dates.searchsorted(begins)))
        month += test_months
    trains = [
        int(dates.searchsorted(dates[0] + pd.DateOffset(months=i * test_months)))
        for i in range(len(starts))
    ]
    return [
        Fold(train, test, end)
        for train, test, end in zip(trains, starts, [*starts[1:], last], strict=False)
    ]


def sharpe(curve: Vector, rate: Vector) -> float | None:
    """Annual Sharpe ratio of a stretch of account values, given each day's risk-free return."""
    stats = sharpe_stats(excess_returns(curve, rate))
    return None if stats is None else stats.sharpe * math.sqrt(TRADING_DAYS)


def excess_returns(curve: Vector, rate: Vector) -> Vector:
    """Daily returns above the risk-free rate. `rate` has one value per account value."""
    previous = curve[:-1]
    returns = np.where(previous > 0, curve[1:] / np.where(previous > 0, previous, 1.0) - 1, 0.0)
    return np.asarray(returns - rate[1:])


def best_variant(curves: Vector, rate: Vector) -> int:
    """Return the column with the highest Sharpe ratio. Ties go to the first column."""
    scores = [sharpe(curves[:, i], rate) for i in range(curves.shape[1])]
    return int(np.argmax([-math.inf if score is None else score for score in scores]))


# Deflated Sharpe ratio


@dataclass(frozen=True)
class SharpeStats:
    """A daily (not annual) Sharpe ratio and the shape of the returns behind it."""

    sharpe: float
    skew: float
    kurtosis: float
    days: int


@dataclass(frozen=True)
class Deflated:
    """The deflated Sharpe ratio. Both Sharpe values are annual.

    `threshold` is the best Sharpe ratio expected from this many attempts with no skill at all.
    `probability` is the confidence that the true Sharpe ratio is above it.
    """

    sharpe: float
    threshold: float
    probability: float
    trials: int


def sharpe_stats(excess: Vector) -> SharpeStats | None:
    """Measure daily excess returns, or return None if they don't vary."""
    if len(excess) < 3:
        return None
    deviation = float(excess.std(ddof=1))
    if deviation < _TINY:
        return None
    z = (excess - excess.mean()) / excess.std()
    return SharpeStats(
        sharpe=float(excess.mean()) / deviation,
        skew=float(np.mean(z**3)),
        kurtosis=float(np.mean(z**4)),
        days=len(excess),
    )


def expected_best(variance: float, trials: int) -> float:
    """Expected highest Sharpe ratio among `trials` strategies that have no skill."""
    if trials < 2:
        return 0.0
    first = _NORMAL.inv_cdf(1 - 1 / trials)
    second = _NORMAL.inv_cdf(1 - 1 / (trials * math.e))
    return math.sqrt(variance) * ((1 - _EULER) * first + _EULER * second)


def deflate(stats: SharpeStats, trials: Sequence[float]) -> Deflated:
    """Compute the deflated Sharpe ratio (Bailey and Lopez de Prado, 2014).

    `trials` holds the daily Sharpe ratio of every version tried, including this one. Versions
    are treated as independent. Similar ones aren't, which makes the result cautious.
    """
    variance = float(np.var(trials, ddof=1)) if len(trials) > 1 else 0.0
    threshold = expected_best(variance, len(trials))
    s = stats.sharpe
    error = math.sqrt(max(_TINY, 1 - stats.skew * s + (stats.kurtosis - 1) / 4 * s**2))
    score = (s - threshold) * math.sqrt(stats.days - 1) / error
    year = math.sqrt(TRADING_DAYS)
    return Deflated(s * year, threshold * year, _NORMAL.cdf(score), max(1, len(trials)))


# Bootstrap

PERCENTILES = (5, 25, 50, 75, 95)


@dataclass(frozen=True)
class Bootstrap:
    """The spread of outcomes over many reshuffled histories.

    Every tuple of five holds the 5th, 25th, 50th, 75th and 95th percentile. `bands` has one
    for each position in `points`, as growth of 1.
    """

    paths: int
    block_days: int
    annual_return: tuple[float, ...]
    sharpe: tuple[float, ...]
    max_drawdown: tuple[float, ...]
    chance_of_loss: float
    chance_of_beating_benchmark: float | None
    points: tuple[int, ...]
    bands: tuple[tuple[float, ...], ...]


def bootstrap(
    returns: Vector,
    rate: Vector,
    benchmark: Vector | None = None,
    *,
    paths: int = 2000,
    block_days: int = 21,
    points: int = 120,
    seed: int = 0,
) -> Bootstrap:
    """Resample daily returns in blocks of random length (Politis and Romano's stationary
    bootstrap).

    Blocks keep short-term patterns such as calm and volatile spells, which resampling single
    days would destroy. The benchmark is resampled on the same days. A fixed seed makes the
    result repeatable.
    """
    days = len(returns)
    if days < 2:
        raise ValueError("The bootstrap needs at least two returns")
    rng = np.random.default_rng(seed)
    marks = np.unique(np.linspace(0, days, min(points, days + 1)).astype(int))
    wealth, theirs = np.ones(paths), np.ones(paths)
    peak, worst = np.ones(paths), np.zeros(paths)
    total, squares = np.zeros(paths), np.zeros(paths)
    bands = [np.ones(len(PERCENTILES))]
    marked = set(marks.tolist())

    day = rng.integers(0, days, paths)
    for step in range(1, days + 1):
        wealth *= 1 + returns[day]
        peak = np.maximum(peak, wealth)
        worst = np.minimum(worst, wealth / peak - 1)
        excess = returns[day] - rate[day]
        total += excess
        squares += excess**2
        if benchmark is not None:
            theirs *= 1 + benchmark[day]
        if step in marked:
            bands.append(np.percentile(wealth, PERCENTILES))
        restart = rng.random(paths) < 1 / block_days
        day = np.where(restart, rng.integers(0, days, paths), (day + 1) % days)

    mean = total / days
    deviation = np.sqrt(np.maximum(0.0, (squares - days * mean**2) / (days - 1)))
    ratio = np.where(deviation > _TINY, mean / np.maximum(deviation, _TINY), 0.0)
    annual = np.maximum(wealth, 0.0) ** (TRADING_DAYS / days) - 1
    return Bootstrap(
        paths=paths,
        block_days=block_days,
        annual_return=_percentiles(annual),
        sharpe=_percentiles(ratio * math.sqrt(TRADING_DAYS)),
        max_drawdown=_percentiles(worst),
        chance_of_loss=float((wealth < 1).mean()),
        chance_of_beating_benchmark=(
            None if benchmark is None else float((wealth > theirs).mean())
        ),
        points=tuple(marks.tolist()),
        bands=tuple(tuple(band.tolist()) for band in bands),
    )


def _percentiles(values: Vector) -> tuple[float, ...]:
    return tuple(float(value) for value in np.percentile(values, PERCENTILES))
