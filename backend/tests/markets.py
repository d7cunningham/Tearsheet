"""Small synthetic markets for engine tests."""

from collections.abc import Mapping, Sequence

import numpy as np

from tearsheet.engine.market import Market, Matrix


def make_market(
    close: Sequence[Sequence[float]] | Matrix,
    open_: Sequence[Sequence[float]] | Matrix | None = None,
    dividend: Mapping[tuple[int, int], float] | None = None,
    split: Mapping[tuple[int, int], float] | None = None,
    volume: float = 1e6,
    start: str = "2024-01-01",
    first_bar: int = 0,
    extra: Mapping[str, Matrix] | None = None,
    cash_rate: float = 0.0,
) -> Market:
    """Build a market on consecutive weekdays. Corporate actions are {(bar, column): value}."""
    closes = np.array(close, dtype=float)
    opens = closes.copy() if open_ is None else np.array(open_, dtype=float)
    dividends, splits = np.zeros_like(closes), np.ones_like(closes)
    for at, value in (dividend or {}).items():
        dividends[at] = value
    for at, value in (split or {}).items():
        splits[at] = value
    return Market(
        dates=np.busday_offset(start, np.arange(len(closes)), roll="forward"),
        tickers=tuple("ABCDEFGHIJ"[: closes.shape[1]]),
        open=opens,
        high=np.fmax(opens, closes),
        low=np.fmin(opens, closes),
        close=closes,
        volume=np.full_like(closes, volume),
        dividend=dividends,
        split=splits,
        extra=extra or {},
        cash_rate=np.full(len(closes), cash_rate),
        first_bar=first_bar,
    )


def random_market(seed: int, bars: int = 300, tickers: int = 4, first_bar: int = 0) -> Market:
    """Build a random market with splits, dividends and interest on cash."""
    rng = np.random.default_rng(seed)
    close = 50 * np.exp(np.cumsum(rng.normal(0, 0.02, (bars, tickers)), axis=0))
    open_ = close * np.exp(rng.normal(0, 0.005, close.shape))
    split: dict[tuple[int, int], float] = {}
    dividend: dict[tuple[int, int], float] = {}
    for column in range(tickers):
        bar = int(rng.integers(20, bars - 20))
        close[bar:, column] /= 2
        open_[bar:, column] /= 2
        split[bar, column] = 2.0
        dividend[int(rng.integers(20, bars - 20)), column] = 0.3
    return make_market(close, open_, dividend, split, first_bar=first_bar, cash_rate=1e-4)
