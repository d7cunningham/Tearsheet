"""The market data a backtest runs on."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property

import numpy as np
import numpy.typing as npt

from tearsheet.engine.errors import EngineError

Matrix = npt.NDArray[np.float64]
Vector = npt.NDArray[np.float64]

PRICE_FIELDS = ("open", "high", "low", "close")
MARKET_FIELDS = (*PRICE_FIELDS, "volume", "dividend", "split")


@dataclass(frozen=True)
class Market:
    """Daily bars for a set of tickers. Matrices have one row per date, one column per ticker.

    Prices are as traded, with NaN where a ticker has no bar. `extra` holds any other daily
    series, such as point-in-time fundamentals. `cash_rate` is what cash earned over each day, or
    zero if it isn't given. Bars before `first_bar` are history a
    strategy can look back on; trading starts at `first_bar`.
    """

    dates: npt.NDArray[np.datetime64]
    tickers: tuple[str, ...]
    open: Matrix
    high: Matrix
    low: Matrix
    close: Matrix
    volume: Matrix
    dividend: Matrix
    split: Matrix
    extra: Mapping[str, Matrix] = field(default_factory=dict)
    cash_rate: Vector | None = None
    first_bar: int = 0

    def __post_init__(self) -> None:
        shape = (len(self.dates), len(self.tickers))
        if not shape[0] or not shape[1]:
            raise EngineError("The market has no data")
        if len(set(self.tickers)) != len(self.tickers):
            raise EngineError("The universe contains duplicate tickers")
        if shape[0] > 1 and not (self.dates[1:] > self.dates[:-1]).all():
            raise EngineError("Dates must be unique and ascending")
        if not 0 <= self.first_bar < shape[0]:
            raise EngineError("first_bar is outside the data")
        for name in MARKET_FIELDS:
            if getattr(self, name).shape != shape:
                raise EngineError(f"{name} has the wrong shape")
        for name, values in self.extra.items():
            if values.shape != shape:
                raise EngineError(f"{name} has the wrong shape")
        if self.cash_rate is not None and self.cash_rate.shape != shape[:1]:
            raise EngineError("cash_rate has the wrong shape")

    def truncate(self, bars: int) -> "Market":
        """Return the market as it looked after its first `bars` bars."""
        return Market(
            dates=self.dates[:bars],
            tickers=self.tickers,
            **{name: getattr(self, name)[:bars].copy() for name in MARKET_FIELDS},
            extra={name: values[:bars].copy() for name, values in self.extra.items()},
            cash_rate=None if self.cash_rate is None else self.cash_rate[:bars].copy(),
            first_bar=self.first_bar,
        )

    def shocked(self, bar: int, factors: Vector) -> "Market":
        """Return a market in which each ticker's price and volume jump at `bar` and stay there.

        Everything before `bar` is the same, so nothing decided before it may change.
        """
        changed = {name: getattr(self, name).copy() for name in MARKET_FIELDS}
        for name in PRICE_FIELDS:
            changed[name][bar:] *= factors
        changed["dividend"][bar + 1 :] *= factors
        changed["volume"][bar:] *= factors**5
        extra = {name: values.copy() for name, values in self.extra.items()}
        for values in extra.values():
            values[bar:] *= factors**5
        return replace(self, **changed, extra=extra)

    @cached_property
    def last_close(self) -> Matrix:
        """Close prices with gaps filled by the previous close, adjusted for any split."""
        filled = self.close.copy()
        for t in range(1, len(filled)):
            filled[t] = np.where(np.isnan(filled[t]), filled[t - 1] / self.split[t], filled[t])
        return filled

    @cached_property
    def split_factor(self) -> Matrix:
        """Shares today per share held before the first bar."""
        return np.asarray(np.cumprod(self.split, axis=0))

    @cached_property
    def return_factor(self) -> Matrix:
        """Shares held after reinvesting every dividend, per share held at the start.

        Multiplying a close by this gives a total return index. Each row depends only on that
        day and earlier ones, so it carries no information from the future. The dividend
        step matches the convention of common adjusted close series.
        """
        previous = np.full_like(self.close, np.nan)
        previous[1:] = self.last_close[:-1] / self.split[1:]
        with np.errstate(invalid="ignore", divide="ignore"):
            kept = 1.0 - self.dividend / previous
        pays = (self.dividend > 0) & np.isfinite(previous)
        if (pays & (kept <= 0)).any():
            t, i = np.argwhere(pays & (kept <= 0))[0]
            raise EngineError(
                f"{self.tickers[i]}: the dividend on {self.dates[t]} exceeds the share price"
            )
        growth = np.where(pays, 1.0 / np.where(pays, kept, 1.0), 1.0)
        return np.asarray(np.cumprod(self.split * growth, axis=0))

    def field_names(self) -> tuple[str, ...]:
        """Names a strategy can request."""
        return (*PRICE_FIELDS, "volume", "raw_close", *self.extra)

    def window(self, name: str, start: int, stop: int, anchor: int | None) -> Matrix:
        """Return rows `start:stop` of a field as a new array, adjusted for corporate actions.

        With an `anchor` bar, prices are scaled so that bar shows its traded price. Without
        one, the first bar does.
        """
        rows = slice(start, stop)
        if name in PRICE_FIELDS:
            base = 1.0 if anchor is None else self.return_factor[anchor]
            return np.asarray(getattr(self, name)[rows] * self.return_factor[rows] / base)
        if name == "volume":
            base = 1.0 if anchor is None else self.split_factor[anchor]
            return np.asarray(self.volume[rows] / self.split_factor[rows] * base)
        if name == "raw_close":
            return np.asarray(self.close[rows].copy())
        if name in self.extra:
            return np.asarray(self.extra[name][rows].copy())
        raise EngineError(f"Unknown field {name!r}. Available: {', '.join(self.field_names())}")
