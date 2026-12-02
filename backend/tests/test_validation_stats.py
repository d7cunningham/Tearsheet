"""Walk-forward folds, the deflated Sharpe ratio and the bootstrap."""

import math

import numpy as np
import pandas as pd
import pytest

from tearsheet.analytics.validation import (
    SharpeStats,
    best_variant,
    bootstrap,
    deflate,
    excess_returns,
    expected_best,
    make_folds,
    sharpe,
    sharpe_stats,
)


def test_folds_roll_forward_without_overlapping() -> None:
    dates = pd.bdate_range("2015-01-01", "2020-03-31")
    folds = make_folds(dates, train_months=24, test_months=12)
    assert [str(dates[f.test].date()) for f in folds] == ["2017-01-02", "2018-01-01", "2019-01-01"]
    assert [str(dates[f.train].date()) for f in folds] == ["2015-01-01", "2016-01-01", "2017-01-02"]
    # Each test ends where the next begins, and the short leftover joins the last one.
    assert [f.end for f in folds] == [folds[1].test, folds[2].test, len(dates) - 1]


def test_a_leftover_of_half_a_test_gets_its_own_fold() -> None:
    dates = pd.bdate_range("2015-01-01", "2018-08-31")
    assert len(make_folds(dates, 24, 12)) == 2
    assert make_folds(dates[:300], 24, 12) == []


def test_deflated_sharpe_matches_the_published_example() -> None:
    """Bailey and Lopez de Prado (2014): an annual Sharpe of 2.5 over 5 years of 250 days."""
    stats = SharpeStats(sharpe=2.5 / math.sqrt(250), skew=-3, kurtosis=10, days=1250)
    variance = 0.5 / 250
    assert expected_best(variance, 100) == pytest.approx(0.1132, abs=1e-4)
    for count, published in ((100, 0.9004), (46, 0.9505)):
        # Evenly split values with exactly the sample variance in the example.
        spread = math.sqrt(variance * (count - 1) / count)
        trials = [spread, -spread] * (count // 2)
        assert deflate(stats, trials).probability == pytest.approx(published, abs=2e-4)


def test_more_attempts_lower_confidence() -> None:
    stats = SharpeStats(0.05, 0, 3, 1000)
    once, often = deflate(stats, [0.05]), deflate(stats, [0.05, 0.0, 0.02, -0.03, 0.01])
    assert once.threshold == 0
    assert often.threshold > 0
    assert often.probability < once.probability


def test_expected_best_matches_simulation() -> None:
    """The published formula is an approximation, within 2% here."""
    draws = np.random.default_rng(1).normal(0, 0.02, (20_000, 50)).max(axis=1)
    assert expected_best(0.02**2, 50) == pytest.approx(draws.mean(), rel=0.02)


def test_sharpe_is_undefined_without_variation() -> None:
    flat = np.ones(50)
    assert sharpe(flat, np.zeros(50)) is None
    assert sharpe_stats(np.zeros(50)) is None
    rising = np.cumprod(1 + np.random.default_rng(0).normal(0.001, 0.01, 50))
    # A version that never traded can't win, whichever column it is in.
    assert best_variant(np.column_stack([flat, rising]), np.zeros(50)) == 1


def test_excess_returns_after_losing_everything() -> None:
    assert excess_returns(np.array([100.0, 0, 0]), np.zeros(3)).tolist() == [-1, 0]


def test_bootstrap_of_constant_returns_has_no_spread() -> None:
    result = bootstrap(np.full(252, 0.001), np.zeros(252), np.full(252, 0.002), paths=50)
    growth = 1.001**252
    assert result.annual_return == pytest.approx([growth - 1] * 5)
    assert result.bands[-1] == pytest.approx([growth] * 5)
    assert (result.points[0], result.points[-1], result.bands[0]) == (0, 252, (1.0,) * 5)
    assert result.max_drawdown == pytest.approx([0] * 5)
    assert (result.chance_of_loss, result.chance_of_beating_benchmark) == (0, 0)


def test_bootstrap_spread_matches_theory() -> None:
    """Politis and Romano (1994) give the exact variance of a resampled total.

    It is the sum of the sample's circular autocovariances, shrinking by the chance that a block
    has ended.
    """
    returns = np.random.default_rng(2).normal(0.0004, 0.01, 2000)
    result = bootstrap(returns, np.zeros(2000), paths=8000)
    logs = np.log(np.array(result.bands[-1]))
    each = np.log1p(returns)
    centred = each - each.mean()
    lags = np.array([centred @ np.roll(centred, -k) for k in range(2000)]) / 2000
    variance = lags[0] + 2 * sum((1 - k / 2000) * (20 / 21) ** k * lags[k] for k in range(1, 2000))
    assert logs[2] == pytest.approx(each.sum(), abs=0.03)
    assert (logs[4] - logs[0]) / (2 * 1.645) == pytest.approx((variance * 2000) ** 0.5, rel=0.03)


def test_bootstrap_keeps_runs_of_days_together() -> None:
    """Alternating blocks of gains and losses only give deep falls if they stay in one piece."""
    returns = np.tile(np.repeat([0.01, -0.01], 20), 25)
    whole = bootstrap(returns, np.zeros(1000), paths=500, block_days=40)
    single = bootstrap(returns, np.zeros(1000), paths=500, block_days=1)
    assert whole.max_drawdown[2] < 1.2 * single.max_drawdown[2]


def test_bootstrap_compares_with_the_benchmark_on_the_same_days() -> None:
    returns = np.random.default_rng(3).normal(0, 0.02, 500)
    result = bootstrap(returns, np.zeros(500), returns - 0.0001, paths=200)
    assert result.chance_of_beating_benchmark == 1
    assert bootstrap(returns, np.zeros(500), paths=200) == bootstrap(
        returns, np.zeros(500), paths=200
    )
