"""Running strategy files in a separate process."""

import time
from pathlib import Path

import numpy as np
import psutil
import pytest

from tearsheet.engine.backtest import run
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import LimitExceededError, LookAheadError, StrategyError
from tearsheet.engine.runner import Limits, describe_strategy, run_strategy
from tearsheet.engine.strategy import BarData, Portfolio, Strategy
from tests.markets import random_market

HEADER = "from tearsheet.engine.strategy import Strategy, SignalStrategy\n"
EQUAL = (
    HEADER
    + """
class Equal(Strategy):
    universe = ["A", "B", "C", "D"]
    schedule = "monthly"
    warmup = 5

    def on_bar(self, data, portfolio):
        print("rebalancing")
        portfolio.set_weights({t: 0.25 for t in data.tickers})
"""
)


def body(code: str) -> str:
    """Return a strategy whose on_bar runs `code`."""
    return HEADER + (
        f"class S(Strategy):\n    universe = ['A']\n    def on_bar(self, d, p):\n        {code}\n"
    )


def test_describe() -> None:
    info = describe_strategy(EQUAL)
    assert (info.name, info.universe, info.warmup) == ("Equal", ("A", "B", "C", "D"), 5)
    # The index can be named on its own.
    index = HEADER + "class S(Strategy):\n    universe = 'sp500'\n"
    assert describe_strategy(index).universe == ("sp500",)
    with pytest.raises(StrategyError, match="universe must be a list of strings"):
        describe_strategy(HEADER + "class S(Strategy):\n    universe = 'SPY'\n")


def test_child_process_gives_the_same_answer() -> None:
    class Equal(Strategy):
        schedule = "monthly"

        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            portfolio.set_weights(dict.fromkeys(data.tickers, 0.25))

    market = random_market(1, first_bar=5)
    config = BacktestConfig(initial_cash=5000, costs=Costs(spread_bps=7))
    here, there = run(Equal, market, config), run_strategy(EQUAL, market, config)

    np.testing.assert_array_equal(here.equity, there.equity)
    assert here.trades.to_dict("list") == there.trades.to_dict("list")
    assert there.config == config
    assert "rebalancing" in there.logs


def test_strategies_can_use_the_usual_libraries() -> None:
    code = (
        "import cvxpy, scipy, sklearn.linear_model; "
        "w = cvxpy.Variable(2); "
        "cvxpy.Problem(cvxpy.Minimize(cvxpy.sum_squares(w - 1)), [cvxpy.sum(w) == 1]).solve(); "
        "print('solved', [round(float(x), 3) for x in w.value])"
    )
    assert "solved [0.5, 0.5]" in run_strategy(body(code), random_market(1)).logs


def test_environment_variables_are_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEARSHEET_SECRET", "hunter2")
    code = "import os; print('names:', sorted(os.environ))"
    logs = run_strategy(body(code), random_market(1)).logs
    assert "names:" in logs
    assert "TEARSHEET" not in logs


def test_errors_name_the_line() -> None:
    with pytest.raises(StrategyError, match=r"ZeroDivisionError.*line 5"):
        run_strategy(body("1 / 0"), random_market(1))
    with pytest.raises(StrategyError, match=r"SyntaxError.*line 1"):
        describe_strategy("def broken(:")


def test_look_ahead_error_survives_the_process_boundary() -> None:
    source = HEADER + (
        "class S(SignalStrategy):\n    universe = ['A']\n"
        "    def signals(self, data):\n        return (data.close.shift(-1) > data.close) / 4\n"
    )
    with pytest.raises(LookAheadError):
        run_strategy(source, random_market(1))


def test_time_limit() -> None:
    with pytest.raises(LimitExceededError, match="after 1 seconds"):
        describe_strategy("while True: pass", Limits(seconds=1))


def test_memory_limit() -> None:
    source = "import time\nhoard = bytearray(b'x' * 600_000_000)\ntime.sleep(30)"
    with pytest.raises(LimitExceededError, match="more than 400 MB"):
        describe_strategy(source, Limits(seconds=20, memory_mb=400))


def test_crash_is_reported() -> None:
    with pytest.raises(StrategyError, match="stopped unexpectedly"):
        describe_strategy("import os; os._exit(3)")


@pytest.mark.parametrize("source", ["x = 1", EQUAL + EQUAL.replace("class Equal", "class Other")])
def test_file_must_define_one_strategy(source: str) -> None:
    with pytest.raises(StrategyError, match="exactly one"):
        describe_strategy(source)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("universe = []", "universe is empty"),
        ("universe = 'SPY'", "universe must be a list"),
        ("universe = ['A']; warmup = -1", "warmup must be"),
        ("universe = ['A']; fundamentals = [1]", "fundamentals must be a list"),
    ],
)
def test_bad_declarations(line: str, message: str) -> None:
    with pytest.raises(StrategyError, match=message):
        describe_strategy(f"{HEADER}class S(Strategy):\n    {line}\n")


def test_background_processes_are_stopped() -> None:
    source = EQUAL + (
        "\nimport subprocess, sys\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "Equal.universe = [str(child.pid)]\n"
    )
    pid = int(describe_strategy(source).universe[0])
    deadline = time.monotonic() + 5
    while psutil.pid_exists(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE


def test_example_strategies_load() -> None:
    folder = Path(__file__).parents[2] / "strategies"
    for file in folder.glob("*.py"):
        assert describe_strategy(file.read_text()).universe
