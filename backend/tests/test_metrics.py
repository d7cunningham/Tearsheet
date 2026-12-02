"""Performance metrics, against hand-computed values."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tearsheet.analytics.metrics import (
    compare,
    measure,
    monthly_returns,
    worst_drawdown,
    yearly_returns,
)


def curve(values: list[float], start: str = "2024-01-01") -> pd.Series:
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def flat_rate(series: pd.Series, rate: float = 0.0) -> pd.Series:
    return pd.Series(rate, index=series.index)


def test_returns_and_ratios() -> None:
    # Daily returns of +10%, -10%, +10%, with a 1% daily risk-free rate.
    values = curve([100, 110, 99, 108.9])
    excess = np.array([0.09, -0.11, 0.09])
    result = measure(values, flat_rate(values, 0.01))

    assert result.total_return == pytest.approx(0.089)
    assert result.volatility == pytest.approx(np.std([0.1, -0.1, 0.1], ddof=1) * 252**0.5)
    assert result.sharpe == pytest.approx(excess.mean() / excess.std(ddof=1) * 252**0.5)
    # Only the -11% day counts as downside, averaged over all three days.
    assert result.sortino == pytest.approx(excess.mean() / (0.11 / 3**0.5) * 252**0.5)
    assert result.calmar == pytest.approx(result.annual_return / 0.1)


def test_annual_return_compounds() -> None:
    dates = pd.DatetimeIndex(["2020-01-01", "2022-01-01"])
    result = measure(pd.Series([100.0, 121.0], index=dates), pd.Series(0.0, index=dates))
    assert result.annual_return == pytest.approx(0.1, abs=1e-3)


def test_drawdown_dates() -> None:
    found = worst_drawdown(curve([100, 120, 90, 60, 110, 120, 115]))
    assert found.depth == pytest.approx(-0.5)
    assert (found.peak, found.trough) == (date(2024, 1, 2), date(2024, 1, 4))
    assert found.recovered == date(2024, 1, 8)
    assert worst_drawdown(curve([100, 50, 70])).recovered is None


@pytest.mark.parametrize("values", [[100.0], [100.0, 100.0, 100.0]])
def test_undefined_ratios_are_none(values: list[float]) -> None:
    result = measure(curve(values), flat_rate(curve(values)))
    assert (result.sharpe, result.sortino, result.calmar) == (None, None, None)


def test_wiped_out_account() -> None:
    result = measure(curve([100, 50, 0, 0]), flat_rate(curve([1, 1, 1, 1])))
    assert result.total_return == -1
    assert result.max_drawdown.depth == -1
    assert np.isfinite(result.volatility)


def test_beta_and_correlation() -> None:
    market = curve((100 * np.cumprod(1 + np.random.default_rng(0).normal(0, 0.01, 500))).tolist())
    doubled = curve([100.0, *(100 * np.cumprod(1 + 2 * market.pct_change().iloc[1:]))])
    result = compare(doubled, market, flat_rate(market))
    assert result.beta == pytest.approx(2)
    assert result.correlation == pytest.approx(1)
    assert compare(curve([1, 1, 1]), curve([1, 2, 3]), flat_rate(curve([1, 1, 1]))).beta is None


def test_calendar_returns_compound_to_the_total() -> None:
    values = curve((100 * np.cumprod(np.full(600, 1.001))).tolist(), start="2022-11-15")
    total = values.iloc[-1] / values.iloc[0]
    assert (1 + monthly_returns(values)).prod() == pytest.approx(total)
    assert (1 + yearly_returns(values)).prod() == pytest.approx(total)
    assert yearly_returns(values).index.tolist() == [2022, 2023, 2024, 2025]
