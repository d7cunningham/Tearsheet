"""Child process that loads and runs one strategy file.

Started by `tearsheet.engine.runner` as `python -m tearsheet.engine.worker MODE JOB_DIR`. It
reads its inputs from the job directory and writes its answer there.
"""

import importlib.util
import inspect
import itertools
import json
import math
import sys
import traceback
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from tearsheet.engine.errors import EngineError, StrategyError
from tearsheet.engine.strategy import SignalStrategy, Strategy

StrategyClass = type[Strategy] | type[SignalStrategy]

MAX_VARIANTS = 200
_FIXED = ("universe", "fundamentals", "warmup", "schedule", "grid")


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
    if strategy.universe == "sp500":
        strategy.universe = ["sp500"]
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
        "variants": variants(strategy),
    }


def variants(strategy: StrategyClass) -> list[dict[str, Any]]:
    """Return every combination in the strategy's grid, starting with its default values."""
    grid = strategy.grid
    if not isinstance(grid, Mapping):
        raise StrategyError('grid must be a dictionary, such as {"window": [50, 100]}')
    choices: dict[str, list[Any]] = {}
    for name, values in grid.items():
        default = getattr(strategy, str(name), None)
        if name in _FIXED or not _is_simple(default):
            raise StrategyError(
                f"grid has {name!r}, which must be a class attribute holding a number, text or "
                f"True/False. It can't be one of {', '.join(_FIXED)}"
            )
        if isinstance(values, str) or not isinstance(values, (Sequence, range)) or not values:
            raise StrategyError(f"The grid values for {name} must be a list")
        if not all(_is_simple(value) for value in values):
            raise StrategyError(f"The grid values for {name} must be numbers, text or True/False")
        choices[name] = list(values)
    if math.prod(map(len, choices.values())) > MAX_VARIANTS:
        raise StrategyError(f"The grid has more than {MAX_VARIANTS} combinations")
    default = {name: getattr(strategy, name) for name in choices}
    combinations = [
        dict(zip(choices, c, strict=True)) for c in itertools.product(*choices.values())
    ]
    return list({json.dumps(c): c for c in (default, *combinations)}.values())


def _is_simple(value: object) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, (int, str))


def with_parameters(strategy: StrategyClass, parameters: Mapping[str, Any]) -> StrategyClass:
    """Return a version of the strategy with different attribute values."""
    if not parameters:
        return strategy
    changed: StrategyClass = type(strategy.__name__, (strategy,), dict(parameters))
    return changed


def main(mode: str, job: Path) -> None:
    """Run one job and record the outcome."""
    answer: dict[str, Any]
    try:
        strategy = load_strategy(job / "strategy.py")
        if mode == "describe":
            answer = describe(strategy)
        elif mode == "variants":
            answer = _run_variants(strategy, job)
        elif mode == "decide":
            answer = _decide(strategy, job)
        else:
            # Imported here because compiling the engine is slow and describing doesn't need it.
            from tearsheet.engine import backtest, serialize

            market = serialize.read_market(job / "market.npz")
            config = serialize.read_config(job / "config.json")
            plan = json.loads((job / "stages.json").read_text(encoding="utf-8"))
            stages = [(bar, with_parameters(strategy, parameters)) for bar, parameters in plan]
            result = backtest.run_stages(stages or [(market.first_bar, strategy)], market, config)
            serialize.write_result(result, job / "result.npz")
            answer = {}
    except EngineError as error:
        line = getattr(error, "line", None) or _line(error)
        answer = {"error": type(error).__name__, "message": str(error), "line": line}
    except Exception as error:
        answer = {"error": "StrategyError", "message": _explain(error), "line": _line(error)}
    (job / "answer.json").write_text(json.dumps(answer), encoding="utf-8")


def _run_variants(strategy: StrategyClass, job: Path) -> dict[str, Any]:
    """Backtest every variant and save their daily account values."""
    import numpy as np

    from tearsheet.engine import backtest, serialize

    market = serialize.read_market(job / "market.npz")
    config = serialize.read_config(job / "config.json")
    curves = []
    versions = variants(strategy)
    runs = [(parameters, config) for parameters in versions]
    for cost in json.loads((job / "costs.json").read_text(encoding="utf-8")):
        costs = replace(config.costs, spread_bps=0.0, slippage_bps=cost)
        runs.append((versions[0], replace(config, costs=costs)))
    for parameters, settings in runs:
        try:
            result = backtest.run(with_parameters(strategy, parameters), market, settings)
        except Exception as error:
            values = ", ".join(f"{name}={value!r}" for name, value in parameters.items())
            message = str(error) if isinstance(error, EngineError) else _explain(error)
            prefix = f"With {values}: " if values else ""
            raise StrategyError(prefix + message, _line(error)) from error
        curves.append(result.equity)
    np.save(job / "curves.npy", np.column_stack(curves))
    return {}


def _decide(strategy: StrategyClass, job: Path) -> dict[str, Any]:
    """Return the orders for new bars, given the account so far."""
    from tearsheet.engine import orders, serialize

    market = serialize.read_market(job / "market.npz")
    account = serialize.read_result(job / "account.npz")
    since = json.loads((job / "since.json").read_text(encoding="utf-8"))
    decisions = orders.decide(strategy, market, account, since)
    return {
        "orders": {
            bar: {ticker: [order.kind, order.value] for ticker, order in placed.items()}
            for bar, placed in decisions.items()
        }
    }


def _line(error: Exception) -> int | None:
    """Find the line of the user's file that an exception came from."""
    if isinstance(error, SyntaxError):
        return error.lineno
    frames = traceback.extract_tb(error.__traceback__)
    ours = str(Path(sys.argv[2], "strategy.py")) if len(sys.argv) > 2 else "strategy.py"
    return next((f.lineno for f in reversed(frames) if f.filename == ours), None)


def _explain(error: Exception) -> str:
    """Describe an exception, pointing at the line in the user's file."""
    line = _line(error)
    where = f" (line {line} of the strategy)" if line else ""
    return f"{type(error).__name__}: {error}{where}"


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
