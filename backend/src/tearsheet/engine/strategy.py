"""The API strategies are written against.

There are two styles:

- `Strategy`: `on_bar` is called at each close and places orders. Use it for rebalancing,
  stops and anything that depends on the current portfolio. It is only ever handed data up
  to the current bar.
- `SignalStrategy`: `signals` returns target weights for every date in one go. Use it for
  simple rules, where it is much faster. It sees the whole history, so the engine re-runs it
  on shortened data and rejects it if any past signal changes.

In both, a decision made at one bar's close can't fill before the next bar.
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.engine.errors import StrategyError
from tearsheet.engine.market import Market, Matrix

Schedule = Literal["daily", "weekly", "monthly", "on_change"]


class _Base:
    universe: ClassVar[Sequence[str]] = ()
    """Tickers the strategy can trade."""

    fundamentals: ClassVar[Sequence[str]] = ()
    """Point-in-time items to load, such as `net_income` or `market_cap`."""

    warmup: ClassVar[int] = 0
    """Bars of history needed before the first decision."""

    grid: ClassVar[Mapping[str, Sequence[Any]]] = {}
    """Values to try for each tunable class attribute when validating, such as
    `{"window": [50, 100, 200]}`. `warmup` must be long enough for all of them."""


class Strategy(_Base):
    """Base class for event-driven strategies."""

    schedule: ClassVar[Schedule] = "daily"
    """When `on_bar` runs: at every close, or at the first close of each week or month. It
    always runs on the first bar of the backtest."""

    def initialize(self) -> None:
        """Set up any state. Called once before the first bar."""

    def on_bar(self, data: "BarData", portfolio: "Portfolio") -> None:
        """Look at `data` and place orders on `portfolio`."""
        raise NotImplementedError


class SignalStrategy(_Base):
    """Base class for strategies that compute all their target weights at once."""

    schedule: ClassVar[Schedule] = "on_change"
    """When to trade towards the weights: whenever they change, or at the first close of each
    period. Positions drift with prices in between."""

    def signals(self, data: "SignalData") -> pd.DataFrame:
        """Return target weights, with one row per date and one column per ticker.

        A row of all NaN means "leave the portfolio alone". A single NaN means zero.
        """
        raise NotImplementedError


class BarData:
    """Market data as it stood at one close.

    Prices are adjusted for splits and dividends and scaled so that the current bar shows its
    real traded price. Every method returns a new object, so nothing here leads to later data.
    """

    def __init__(self, market: Market, bar: int) -> None:
        self._market = market
        self._bar = bar

    @property
    def date(self) -> pd.Timestamp:
        """The current date."""
        return pd.Timestamp(self._market.dates[self._bar])

    @property
    def tickers(self) -> tuple[str, ...]:
        """The universe, in column order."""
        return self._market.tickers

    def array(self, name: str, bars: int) -> Matrix:
        """Return the last `bars` rows of a field, ending with the current bar.

        Rows from before the data starts are NaN.
        """
        if bars < 1:
            raise StrategyError("bars must be at least 1")
        stop = self._bar + 1
        values = self._market.window(name, max(0, stop - bars), stop, anchor=self._bar)
        if len(values) < bars:
            padding = np.full((bars - len(values), values.shape[1]), np.nan)
            values = np.vstack([padding, values])
        return values

    def history(self, name: str, bars: int) -> pd.DataFrame:
        """Like `array`, as a DataFrame indexed by date, without rows before the data starts."""
        available = min(bars, self._bar + 1)
        dates = self._market.dates[self._bar + 1 - available : self._bar + 1].copy()
        return pd.DataFrame(
            self.array(name, available),
            index=pd.DatetimeIndex(dates),
            columns=list(self.tickers),
        )

    def current(self, name: str = "close") -> pd.Series:
        """Return the current bar's value for every ticker, NaN where there is none."""
        return pd.Series(self.array(name, 1)[0], index=list(self.tickers), name=name)


class SignalData:
    """The whole price history, for `SignalStrategy`.

    Prices are total return series that start at the traded price and grow with reinvested
    dividends. Use `field("raw_close")` for rules about the actual price level.
    """

    def __init__(self, market: Market) -> None:
        self._market = market

    def field(self, name: str) -> pd.DataFrame:
        """Return a field for all dates and tickers."""
        return pd.DataFrame(
            self._market.window(name, 0, len(self._market.dates), anchor=None),
            index=pd.DatetimeIndex(self._market.dates.copy()),
            columns=list(self._market.tickers),
        )

    @property
    def close(self) -> pd.DataFrame:
        """Closing prices."""
        return self.field("close")


class Portfolio:
    """The account, and the way to place orders.

    Orders placed at this close fill on a later bar. Sizes given as weights are converted to
    shares at the fill price.
    """

    def __init__(
        self,
        tickers: tuple[str, ...],
        cash: float,
        equity: float,
        positions: npt.NDArray[np.float64],
        prices: npt.NDArray[np.float64],
        max_leverage: float,
    ) -> None:
        self._tickers = tickers
        self._index = {ticker: i for i, ticker in enumerate(tickers)}
        self._cash = cash
        self._equity = equity
        self._positions = positions.copy()
        self._prices = prices.copy()
        self._max_leverage = max_leverage
        self._weights: dict[int, float] = {}
        self._shares: dict[int, float] = {}

    @property
    def cash(self) -> float:
        """Cash at this close."""
        return self._cash

    @property
    def equity(self) -> float:
        """Cash plus the value of all positions at this close."""
        return self._equity

    @property
    def positions(self) -> dict[str, float]:
        """Shares held, for tickers with a position."""
        return {t: float(s) for t, s in zip(self._tickers, self._positions, strict=True) if s}

    @property
    def weights(self) -> dict[str, float]:
        """Share of equity held in each ticker with a position."""
        return {
            t: s * self._prices[self._index[t]] / self._equity for t, s in self.positions.items()
        }

    def set_weights(self, weights: Mapping[str, float]) -> None:
        """Rebalance the whole portfolio. Tickers not mentioned are sold."""
        targets = {self._lookup(ticker): _number(w, ticker) for ticker, w in weights.items()}
        self._check_gross(targets.values())
        self._shares.clear()
        self._weights = dict.fromkeys(range(len(self._tickers)), 0.0) | targets

    def set_weight(self, ticker: str, weight: float) -> None:
        """Trade one ticker to a share of equity, leaving the others alone."""
        i = self._lookup(ticker)
        self._weights[i] = _number(weight, ticker)
        self._check_gross(self._weights.values())
        self._shares.pop(i, None)

    def order(self, ticker: str, shares: float) -> None:
        """Buy shares, or sell them if negative."""
        i = self._lookup(ticker)
        if i in self._weights:
            raise StrategyError(f"{ticker} already has a target weight on this bar")
        self._shares[i] = self._shares.get(i, 0.0) + _number(shares, ticker)

    def close(self, ticker: str) -> None:
        """Sell the whole position in one ticker, or buy back a short."""
        self.set_weight(ticker, 0.0)

    def _lookup(self, ticker: str) -> int:
        try:
            return self._index[ticker]
        except KeyError:
            raise StrategyError(f"{ticker!r} is not in the strategy's universe") from None

    def _check_gross(self, weights: Any) -> None:  # noqa: ANN401
        gross = sum(abs(w) for w in weights)
        # Optimizers such as CVXPY return weights that add up to 1 only to about six digits.
        if gross > self._max_leverage * (1 + _ROUNDING):
            raise StrategyError(
                f"Target weights add up to {gross:.4f}, above max_leverage {self._max_leverage}"
            )


_ROUNDING = 1e-6
"""How far target weights may go over max_leverage, so a solver's rounding isn't an error."""


def _number(value: float, ticker: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise StrategyError(f"The order for {ticker} is {number}, not a finite number")
    return number
