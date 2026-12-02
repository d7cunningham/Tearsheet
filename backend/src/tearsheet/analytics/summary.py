"""Headline performance numbers. The full set of metrics comes with the strategy report."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Summary:
    """Performance of an equity curve. All values are fractions, so 0.1 is 10%."""

    total_return: float
    annual_return: float
    max_drawdown: float


def summarise(curve: pd.Series) -> Summary:
    """Summarise a curve of account values indexed by date."""
    values = curve.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(curve.index)
    growth = values[-1] / values[0]
    years = (dates[-1] - dates[0]).days / 365.25
    return Summary(
        total_return=float(growth - 1),
        annual_return=float(growth ** (1 / years) - 1) if years > 0 else 0.0,
        max_drawdown=float((values / np.maximum.accumulate(values) - 1).min()),
    )
