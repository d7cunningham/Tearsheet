"""What counts as another version of a strategy."""

from pathlib import Path

import pytest

from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.research_log import ResearchLog, version_key

SOURCE = '''
class S(Strategy):
    """Docs."""
    window = 200
    grid = {"window": [100, 200]}

    def on_bar(self, data, portfolio):
        portfolio.set_weights({"SPY": 0.5})
'''
CONFIG = BacktestConfig()


def key(source: str = SOURCE, window: int = 200, config: BacktestConfig = CONFIG) -> str:
    return version_key(source, {"window": window}, config)


@pytest.mark.parametrize(
    ("old", "new"),
    [("Docs.", "Better docs."), ("[100, 200]", "[50]"), ("0.5})", "0.5 })  # half")],
)
def test_cosmetic_changes_are_the_same_version(old: str, new: str) -> None:
    assert key(SOURCE.replace(old, new)) == key()


def test_an_edited_default_matches_the_same_value_from_the_grid() -> None:
    assert key(SOURCE.replace("window = 200", "window = 100"), window=100) == key(window=100)


def test_real_changes_are_new_versions() -> None:
    others = [
        key(SOURCE.replace("0.5", "0.6")),
        key(window=100),
        key(config=BacktestConfig(costs=Costs(spread_bps=0))),
    ]
    assert len({key(), *others}) == 4


def test_trials_count_each_version_once(tmp_path: Path) -> None:
    log = ResearchLog(tmp_path)
    log.record_trials("A", {"x": 0.1, "y": 0.2, "idle": None})
    log.record_trials("A", {"x": 0.3})
    log.record_trials("B", {"z": 0.9})
    assert log.trials("A") == [0.3, 0.2]
    assert log.trials("C") == []
