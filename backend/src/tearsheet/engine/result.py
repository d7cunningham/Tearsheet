"""What a backtest returns."""

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Matrix


@dataclass(frozen=True)
class BacktestResult:
    """Daily account history and trades for one run.

    `positions` holds as-traded shares at each close, and `weights` their share of equity.
    `trades` has one row per fill. `cost` there is everything lost to spread, slippage,
    impact and commission. `interest` is what idle cash earned. `open_orders` are orders placed on
    the last bar, which had no later bar to fill on.
    """

    dates: npt.NDArray[np.datetime64]
    tickers: tuple[str, ...]
    equity: npt.NDArray[np.float64]
    cash: npt.NDArray[np.float64]
    positions: Matrix
    weights: Matrix
    trades: pd.DataFrame
    financing: float
    config: BacktestConfig
    interest: float = 0.0
    warnings: tuple[str, ...] = ()
    open_orders: dict[str, str] = field(default_factory=dict)
    logs: str = ""

    @property
    def equity_curve(self) -> pd.Series:
        """Equity at each close, indexed by date."""
        return pd.Series(self.equity, index=pd.DatetimeIndex(self.dates), name="equity")

    @property
    def returns(self) -> pd.Series:
        """Daily returns, starting from the second bar."""
        return self.equity_curve.pct_change().iloc[1:]
