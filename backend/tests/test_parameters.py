"""Parameter grids, and replacing a strategy partway through a run."""

from typing import Any

import numpy as np
import pandas as pd
import pytest

from tearsheet.engine.backtest import run, run_stages
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.errors import StrategyError
from tearsheet.engine.runner import describe_strategy, run_strategy, run_variants
from tearsheet.engine.strategy import BarData, Portfolio, SignalData, SignalStrategy, Strategy
from tearsheet.engine.worker import variants, with_parameters
from tests.markets import random_market

SOURCE = """
from tearsheet.engine.strategy import Strategy

class Hold(Strategy):
    universe = ["A", "B", "C", "D"]
    schedule = "monthly"
    size = 0.1
    grid = {"size": [0.2, 0.1], "ticker": ["A", "B"]}
    ticker = "A"

    def on_bar(self, data, portfolio):
        portfolio.set_weights({self.ticker: self.size})
"""


class Signals(SignalStrategy):
    schedule = "monthly"
    size = 0.1

    def signals(self, data: SignalData) -> pd.DataFrame:
        return data.close * 0 + self.size


class Events(Strategy):
    schedule = "monthly"
    size = 0.1

    def initialize(self) -> None:
        self.calls = 0

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        self.calls += 1
        portfolio.set_weights(
            {t: self.size for t, p in data.current("close").items() if np.isfinite(p)}  # type: ignore[misc]
        )


def test_variants_start_with_the_defaults_and_have_no_repeats() -> None:
    info = describe_strategy(SOURCE)
    assert info.variants == (
        {"size": 0.1, "ticker": "A"},
        {"size": 0.2, "ticker": "A"},
        {"size": 0.2, "ticker": "B"},
        {"size": 0.1, "ticker": "B"},
    )
    assert variants(Events) == [{}]


@pytest.mark.parametrize(
    ("grid", "message"),
    [
        ({"sise": [1]}, "sise"),
        ({"warmup": [1]}, "can't be one of"),
        ({"size": 0.1}, "must be a list"),
        ({"size": []}, "must be a list"),
        ({"size": [None]}, "must be numbers"),
        ({"size": [float("nan")]}, "must be numbers"),
        ({"size": range(201)}, "more than 200"),
        (["size"], "must be a dictionary"),
    ],
)
def test_bad_grids(grid: Any, message: str) -> None:  # noqa: ANN401
    with pytest.raises(StrategyError, match=message):
        variants(with_parameters(Events, {"grid": grid}))


def test_run_variants_matches_running_each_one() -> None:
    market, config = random_market(3, first_bar=5), BacktestConfig()
    curves = run_variants(SOURCE, market, config)
    assert curves.shape == (295, 4)
    for column, changes in ((0, SOURCE), (1, SOURCE.replace("size = 0.1", "size = 0.2"))):
        np.testing.assert_array_equal(
            curves[:, column], run_strategy(changes, market, config).equity
        )


def test_a_failing_variant_is_named() -> None:
    source = SOURCE.replace("[0.2, 0.1]", "[0.1, 7.0]")
    with pytest.raises(StrategyError, match=r"With size=7.0, ticker='A': .*max_leverage") as caught:
        run_variants(source, random_market(1), BacktestConfig())
    assert (
        caught.value.line
        == source.splitlines().index("        portfolio.set_weights({self.ticker: self.size})") + 1
    )


@pytest.mark.parametrize("strategy", [Signals, Events])
def test_switching_takes_effect_on_the_next_bar(strategy: Any) -> None:  # noqa: ANN401
    market = random_market(4)
    bigger = with_parameters(strategy, {"size": 0.2})
    switch = 150  # Mid-month, so only the switch itself makes it trade.
    switched = run_stages([(0, strategy), (switch, bigger)], market)
    before = run(strategy, market)
    np.testing.assert_array_equal(switched.equity[: switch + 1], before.equity[: switch + 1])
    exposure = switched.weights.sum(axis=1)
    assert exposure[switch] < 0.5
    assert exposure[switch + 1] > 0.7


def test_both_styles_switch_identically() -> None:
    """Gaps in prices are excluded, as the two example strategies treat them differently."""
    market = random_market(6)
    for prices in (market.open, market.close):
        prices[:] = pd.DataFrame(prices).ffill().bfill().to_numpy()
    results = [
        run_stages([(0, s), (77, with_parameters(s, {"size": 0.24}))], market)
        for s in (Signals, Events)
    ]
    np.testing.assert_allclose(results[0].equity, results[1].equity, rtol=1e-12)


@pytest.mark.parametrize(
    "stages", [[], [(1, Events)], [(0, Events), (0, Events)], [(0, Events), (300, Events)]]
)
def test_bad_stages(stages: Any) -> None:  # noqa: ANN401
    with pytest.raises(StrategyError, match="tage"):
        run_stages(stages, random_market(1))
