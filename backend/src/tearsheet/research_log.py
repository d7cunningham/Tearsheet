"""A record of what has been tried, kept so that results can be judged honestly.

The logs only ever grow:

- `trials.jsonl` has every version of every strategy that has been backtested.
- `holdout.jsonl` has every look at the locked holdout period.
- `forward.jsonl` has every forward test ever started, including deleted ones.
"""

import ast
import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tearsheet.engine.config import BacktestConfig


class ResearchLog:
    """Reads and appends to the logs under the storage directory."""

    def __init__(self, storage: Path) -> None:
        self._trials = storage / "trials.jsonl"
        self._holdout = storage / "holdout.jsonl"
        self._forward = storage / "forward.jsonl"

    def record_trials(self, strategy: str, sharpes: Mapping[str, float | None]) -> None:
        """Record versions of a strategy as {version key: daily Sharpe ratio}."""
        rows = [
            {"time": _now(), "strategy": strategy, "key": key, "sharpe": sharpe}
            for key, sharpe in sharpes.items()
        ]
        _append(self._trials, rows)

    def trials(self, strategy: str) -> list[float]:
        """Return the latest daily Sharpe ratio of each version tried.

        Running the same version again doesn't count twice. Versions that never traded have no
        Sharpe ratio and are left out.
        """
        latest = {
            row["key"]: row["sharpe"] for row in _read(self._trials) if row["strategy"] == strategy
        }
        return [float(sharpe) for sharpe in latest.values() if sharpe is not None]

    def record_holdout(self, strategy: str, source: str) -> int:
        """Record a look at the holdout and return how many there have been for this strategy."""
        code = hashlib.sha256(source.encode()).hexdigest()
        _append(self._holdout, [{"time": _now(), "strategy": strategy, "code": code}])
        return sum(row["strategy"] == strategy for row in self.holdout_uses())

    def holdout_uses(self) -> list[dict[str, Any]]:
        """Return every look at the holdout, oldest first."""
        return _read(self._holdout)

    def record_forward(self, test_id: str, strategy: str) -> None:
        """Record that a forward test was started."""
        _append(self._forward, [{"time": _now(), "id": test_id, "strategy": strategy}])

    def forward_tests(self) -> list[dict[str, Any]]:
        """Return every forward test ever started, oldest first."""
        return _read(self._forward)


def version_key(source: str, parameters: Mapping[str, Any], config: BacktestConfig) -> str:
    """Identify one version of a strategy.

    Comments, formatting, docstrings and the grid itself don't make a new version. Changing the
    logic, a parameter or the settings does.
    """
    return _fingerprint(source, parameters, asdict(config))


def result_version(source: str, settings: Mapping[str, Any]) -> str:
    """Identify the logic, default parameters and settings behind a saved result.

    `settings` is the dictionary stored in reports.
    """
    return _fingerprint(source, {}, settings)


def _fingerprint(source: str, parameters: Mapping[str, Any], settings: Mapping[str, Any]) -> str:
    tree = ast.parse(source)
    ignored = {"grid", *parameters}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)):
            node.body = [item for item in node.body if not _is_text(item)]
        if isinstance(node, ast.ClassDef):
            node.body = [item for item in node.body if not _assigned(item) & ignored]
    parts = [ast.dump(tree), dict(parameters), dict(settings)]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


def _is_text(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _assigned(node: ast.stmt) -> set[str]:
    targets: list[ast.expr] = []
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, ast.AnnAssign):
        targets = [node.target]
    return {target.id for target in targets if isinstance(target, ast.Name)}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _append(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, allow_nan=False) + "\n" for row in rows)
    with path.open("a", encoding="utf-8") as file:
        file.write(text)


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
