"""Look-ahead protection."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from tearsheet.engine.backtest import run
from tearsheet.engine.errors import LookAheadError
from tearsheet.engine.market import Market
from tearsheet.engine.strategy import BarData, Portfolio, SignalData, SignalStrategy, Strategy
from tests.markets import make_market, random_market


def with_scrambled_future(market: Market, cut: int) -> Market:
    """Return the same market up to `cut` bars, and unrelated prices after it."""
    other = random_market(999, len(market.dates), len(market.tickers))
    blend = {
        name: np.vstack([getattr(market, name)[:cut], getattr(other, name)[cut:]])
        for name in ("open", "high", "low", "close", "volume", "dividend", "split")
    }
    return replace(market, **blend)  # type: ignore[arg-type]


class Momentum(Strategy):
    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        close = data.history("close", 20)
        portfolio.set_weights({str((close.iloc[-1] / close.iloc[0]).idxmax()): 1.0})


@pytest.mark.parametrize("cut", [50, 137, 250, 299])
def test_the_future_cannot_change_the_past(cut: int) -> None:
    market = random_market(7, first_bar=20)
    original = run(Momentum, market)
    altered = run(Momentum, with_scrambled_future(market, cut))
    bars = cut - market.first_bar
    np.testing.assert_array_equal(original.equity[:bars], altered.equity[:bars])
    np.testing.assert_array_equal(original.positions[:bars], altered.positions[:bars])


def test_bar_data_ends_at_the_current_bar() -> None:
    market = random_market(2)
    for bar in (0, 5, 299):
        data = BarData(market, bar)
        for name in ("open", "close", "volume", "raw_close"):
            values = data.array(name, 1000)
            assert len(values) == 1000
            assert data.history(name, 1000).index[-1] == pd.Timestamp(market.dates[bar])
            assert values.base is None or len(values.base) <= 1000
        np.testing.assert_allclose(data.array("close", 1)[0], market.close[bar])


def test_strategy_cannot_modify_the_market() -> None:
    market = make_market(close=[[10], [11], [12]])
    data = BarData(market, 2)
    data.array("raw_close", 3)[:] = 0
    data.array("close", 3)[:] = 0
    assert market.close[:, 0].tolist() == [10, 11, 12]


def test_adjusted_history_is_scaled_to_the_current_bar() -> None:
    market = make_market(close=[[100], [50], [49]], split={(1, 0): 2.0}, dividend={(2, 0): 1.0})
    # Before the dividend is paid, history only reflects the split.
    assert BarData(market, 1).array("close", 2)[:, 0].tolist() == pytest.approx([50, 50])
    # A $1 dividend on a $50 price scales earlier prices by 0.98.
    assert BarData(market, 2).array("close", 3)[:, 0].tolist() == pytest.approx([49, 49, 49])
    assert BarData(market, 2).array("volume", 3)[:, 0].tolist() == pytest.approx([2e6, 1e6, 1e6])


class Honest(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        close = data.close
        above = close > close.rolling(20).mean()
        return above.div(above.sum(axis=1).clip(lower=1), axis=0)


class PeeksOneBar(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        rises = data.close.shift(-1) > data.close
        return rises.div(rises.sum(axis=1).clip(lower=1), axis=0)


class UsesFullSampleMean(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        return (data.close > data.close.mean()) / 4


class UsesCentredWindow(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        return (data.close > data.close.rolling(11, center=True).mean()) / 4


class SellsBeforeCrashes(SignalStrategy):
    """Such days are rare, so cutting off the data almost never shows it."""

    def signals(self, data: SignalData) -> pd.DataFrame:
        return (data.close.shift(-1) / data.close > 0.75) / 4


class BuysBeforeBusyDays(SignalStrategy):
    def signals(self, data: SignalData) -> pd.DataFrame:
        volume = data.field("volume")
        return (volume.shift(-1) > 3 * volume) / 4


def test_honest_signals_pass() -> None:
    assert len(run(Honest, random_market(4)).equity) == 300


@pytest.mark.parametrize(
    "cheat",
    [PeeksOneBar, UsesFullSampleMean, UsesCentredWindow, SellsBeforeCrashes, BuysBeforeBusyDays],
)
def test_signals_that_use_the_future_are_rejected(cheat: type[SignalStrategy]) -> None:
    with pytest.raises(LookAheadError, match="Look-ahead bias"):
        run(cheat, random_market(4))
