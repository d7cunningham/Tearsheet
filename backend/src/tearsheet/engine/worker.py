"""Child process that loads and runs one strategy file.

Started by `tearsheet.engine.runner` as `python -m tearsheet.engine.worker MODE JOB_DIR`. It
reads its inputs from the job directory and writes its answer there.
"""

import importlib.util
import inspect
import json
import sys
import traceback
from pathlib import Path
from typing import Any

from tearsheet.engine.errors import EngineError, StrategyError
from tearsheet.engine.strategy import SignalStrategy, Strategy

StrategyClass = type[Strategy] | type[SignalStrategy]


def load_strategy(path: Path) -> StrategyClass:
    """Import a strategy file and return the one strategy class it defines."""
    spec = importlib.util.spec_from_file_location("user_strategy", path)
    if spec is None or spec.loader is None:
        raise StrategyError(f"Can't load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["user_strategy"] = module
    spec.loader.exec_module(module)
    found: list[StrategyClass] = [
        item
        for item in vars(module).values()
        if inspect.isclass(item)
        and issubclass(item, (Strategy, SignalStrategy))
        and item.__module__ == "user_strategy"
    ]
    if len(found) != 1:
        raise StrategyError(
            f"The file must define exactly one Strategy or SignalStrategy class, found {len(found)}"
        )
    return found[0]


def describe(strategy: StrategyClass) -> dict[str, Any]:
    """Return what the parent needs to know to load data."""
    for name in ("universe", "fundamentals"):
        value = getattr(strategy, name)
        if isinstance(value, str) or not all(isinstance(item, str) for item in value):
            raise StrategyError(f"{name} must be a list of strings")
    if not strategy.universe:
        raise StrategyError("The strategy's universe is empty")
    if not isinstance(strategy.warmup, int) or strategy.warmup < 0:
        raise StrategyError("warmup must be a whole number of bars, zero or more")
    return {
        "name": strategy.__name__,
        "universe": list(strategy.universe),
        "fundamentals": list(strategy.fundamentals),
        "warmup": strategy.warmup,
        "schedule": strategy.schedule,
    }


def main(mode: str, job: Path) -> None:
    """Run one job and record the outcome."""
    answer: dict[str, Any]
    try:
        strategy = load_strategy(job / "strategy.py")
        if mode == "describe":
            answer = describe(strategy)
        else:
            # Imported here because compiling the engine is slow and describing doesn't need it.
            from tearsheet.engine import backtest, serialize

            market = serialize.read_market(job / "market.npz")
            config = serialize.read_config(job / "config.json")
            result = backtest.run(strategy, market, config)
            serialize.write_result(result, job / "result.npz")
            answer = {}
    except EngineError as error:
        answer = {"error": type(error).__name__, "message": str(error)}
    except Exception as error:
        answer = {"error": "StrategyError", "message": _explain(error)}
    (job / "answer.json").write_text(json.dumps(answer), encoding="utf-8")


def _explain(error: Exception) -> str:
    """Describe an exception, pointing at the line in the user's file."""
    frames = traceback.extract_tb(error.__traceback__)
    line = next((f.lineno for f in reversed(frames) if f.filename.endswith("strategy.py")), None)
    if isinstance(error, SyntaxError):
        line = error.lineno
    where = f" (line {line} of the strategy)" if line else ""
    return f"{type(error).__name__}: {error}{where}"


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
