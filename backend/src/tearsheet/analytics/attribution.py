"""Factor attribution: how much of a return comes from known sources."""

from dataclasses import dataclass
from datetime import date

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.analytics.metrics import TRADING_DAYS

FACTORS = ("market", "size", "value", "profitability", "investment", "momentum")
MIN_DAYS = 126


@dataclass(frozen=True)
class Estimate:
    """A regression coefficient with its uncertainty."""

    name: str
    value: float
    standard_error: float
    t_stat: float


@dataclass(frozen=True)
class Attribution:
    """Result of regressing excess returns on the factors. `alpha` is per year."""

    alpha: Estimate
    loadings: tuple[Estimate, ...]
    r_squared: float
    days: int
    start: date
    end: date


def attribute(returns: pd.Series, factors: pd.DataFrame) -> Attribution | None:
    """Regress daily returns on the Fama-French five factors plus momentum.

    `factors` is indexed by date with a `risk_free` column. Days without factor data are left
    out. Returns None with under six months of overlap, or if the returns barely vary.
    """
    joined = factors.join(returns.rename("returns"), how="inner").dropna()
    if len(joined) < MIN_DAYS:
        return None
    y = (joined["returns"] - joined["risk_free"]).to_numpy()
    if joined["returns"].std() < 1e-9:
        return None
    x = np.column_stack([np.ones(len(joined)), joined[list(FACTORS)].to_numpy()])
    coefficients, errors, r_squared = regress(y, x)
    t_stats = coefficients / errors
    dates = pd.DatetimeIndex(joined.index)
    return Attribution(
        alpha=Estimate(
            "alpha",
            float(coefficients[0] * TRADING_DAYS),
            float(errors[0] * TRADING_DAYS),
            float(t_stats[0]),
        ),
        loadings=tuple(
            Estimate(name, float(c), float(e), float(t))
            for name, c, e, t in zip(
                FACTORS, coefficients[1:], errors[1:], t_stats[1:], strict=True
            )
        ),
        r_squared=r_squared,
        days=len(joined),
        start=dates[0].date(),
        end=dates[-1].date(),
    )


def regress(
    y: npt.NDArray[np.float64], x: npt.NDArray[np.float64]
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64], float]:
    """Ordinary least squares with Newey-West standard errors.

    Daily returns have changing volatility and some autocorrelation, so the textbook standard
    errors would make results look more certain than they are.
    """
    n, k = x.shape
    coefficients = np.linalg.lstsq(x, y, rcond=None)[0]
    residuals = y - x @ coefficients
    scores = x * residuals[:, None]
    middle = scores.T @ scores
    lags = int(4 * (n / 100) ** (2 / 9))
    for lag in range(1, lags + 1):
        cross = scores[lag:].T @ scores[:-lag]
        middle += (1 - lag / (lags + 1)) * (cross + cross.T)
    bread = np.linalg.inv(x.T @ x)
    covariance = bread @ middle @ bread * n / (n - k)
    r_squared = 1 - residuals.var() / y.var()
    return coefficients, np.sqrt(np.diag(covariance)), float(r_squared)
