"""Module boundary checks.

A backtest must never touch the network. Rather than rely on convention, these tests
parse the engine's source and fail if it imports anything that could fetch data.
"""

import ast
from pathlib import Path

import pytest

import tearsheet

PACKAGE_ROOT = Path(tearsheet.__file__).parent

ENGINE_FORBIDDEN = (
    "tearsheet.api",
    "tearsheet.data",
    "tearsheet.research",
    "aiohttp",
    "http",
    "httpx",
    "httpx2",
    "requests",
    "socket",
    "urllib",
    "urllib3",
    "yfinance",
)


def imported_modules(source: str, package: str) -> set[str]:
    """Return absolute names of everything `source` imports, resolving relative imports."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parents = package.split(".")
                anchor = parents[: len(parents) - node.level + 1]
                base = ".".join([*anchor, base] if base else anchor)
            found.add(base)
            found.update(f"{base}.{alias.name}" for alias in node.names)
    return found


def violations(source: str, package: str) -> set[str]:
    return {
        module
        for module in imported_modules(source, package)
        if any(module == name or module.startswith(f"{name}.") for name in ENGINE_FORBIDDEN)
    }


def test_engine_has_no_route_to_external_data() -> None:
    files = list((PACKAGE_ROOT / "engine").rglob("*.py"))
    assert files, "engine package not found"

    for path in files:
        package = ".".join(("tearsheet", *path.parent.relative_to(PACKAGE_ROOT).parts))
        bad = violations(path.read_text(encoding="utf-8"), package)
        assert not bad, f"{path.name} imports {sorted(bad)}"


@pytest.mark.parametrize(
    "source",
    [
        "import requests",
        "import urllib.request",
        "from tearsheet.data import cache",
        "from tearsheet import data",
        "from .. import data",
        "from ..data.cache import load",
    ],
)
def test_checker_catches_forbidden_imports(source: str) -> None:
    assert violations(source, "tearsheet.engine")


@pytest.mark.parametrize("source", ["import math", "from . import costs", "import httptools"])
def test_checker_allows_other_imports(source: str) -> None:
    assert not violations(source, "tearsheet.engine")
