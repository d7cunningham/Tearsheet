"""Run strategy files in a separate process, with time and memory limits.

The child gets a nearly empty environment, so it can't read API keys from it, and it can't
take down the parent by crashing or running out of memory. This contains mistakes. It is
**not** a security boundary: the child can still read files and use the network, so only run
code you trust.
"""

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import psutil

from tearsheet.engine import errors, serialize
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market
from tearsheet.engine.orders import Order
from tearsheet.engine.result import BacktestResult

_PASSED_THROUGH = ("PATH", "TMPDIR", "LANG", "NUMBA_CACHE_DIR")
_POLL_SECONDS = 0.02
_LOG_LIMIT = 64_000


@dataclass(frozen=True)
class Limits:
    """Resource limits for one strategy process. Setting `cancel` stops it early."""

    seconds: float = 120.0
    memory_mb: float = 4096.0
    cancel: threading.Event | None = None


@dataclass(frozen=True)
class StrategyInfo:
    """What a strategy file declares about itself.

    `variants` holds the parameter values of every version to try, starting with the defaults.
    It is a single empty dictionary for a strategy without a grid.
    """

    name: str
    universe: tuple[str, ...]
    fundamentals: tuple[str, ...]
    warmup: int
    schedule: str
    variants: tuple[dict[str, Any], ...] = ({},)


def describe_strategy(source: str, limits: Limits | None = None) -> StrategyInfo:
    """Read a strategy's universe and data needs without running it in this process."""
    with _job(source) as job:
        answer, _ = _execute("describe", job, limits or Limits())
    return StrategyInfo(
        name=str(answer["name"]),
        universe=tuple(answer["universe"]),
        fundamentals=tuple(answer["fundamentals"]),
        warmup=int(answer["warmup"]),
        schedule=str(answer["schedule"]),
        variants=tuple(answer["variants"]),
    )


def run_strategy(
    source: str,
    market: Market,
    config: BacktestConfig | None = None,
    limits: Limits | None = None,
    stages: Sequence[tuple[int, Mapping[str, Any]]] = (),
) -> BacktestResult:
    """Backtest a strategy given as source code.

    `stages` optionally lists (first bar, parameter values) to switch to during the run.
    """
    with _job(source) as job:
        serialize.write_market(market, job / "market.npz")
        serialize.write_config(config or BacktestConfig(), job / "config.json")
        (job / "stages.json").write_text(json.dumps(list(stages)), encoding="utf-8")
        _, logs = _execute("run", job, limits or Limits())
        return serialize.read_result(job / "result.npz", logs)


def run_variants(
    source: str,
    market: Market,
    config: BacktestConfig,
    limits: Limits | None = None,
    costs: Sequence[float] = (),
) -> npt.NDArray[np.float64]:
    """Backtest every variant of a strategy.

    Returns daily account values from the first trading bar, with one column per variant. After
    those come the default version's values if each trade cost `costs` basis points instead.
    """
    with _job(source) as job:
        serialize.write_market(market, job / "market.npz")
        serialize.write_config(config, job / "config.json")
        (job / "costs.json").write_text(json.dumps(list(costs)), encoding="utf-8")
        _execute("variants", job, limits or Limits())
        curves: npt.NDArray[np.float64] = np.load(job / "curves.npy", allow_pickle=False)
        return curves


def decide_orders(
    source: str, market: Market, account: BacktestResult, since: int, limits: Limits | None = None
) -> dict[int, dict[str, Order]]:
    """Ask a strategy what it orders on each bar from `since` on. See `orders.decide`."""
    with _job(source) as job:
        serialize.write_market(market, job / "market.npz")
        serialize.write_result(account, job / "account.npz")
        (job / "since.json").write_text(json.dumps(since), encoding="utf-8")
        answer, _ = _execute("decide", job, limits or Limits())
    return {
        int(bar): {ticker: Order(kind, float(value)) for ticker, (kind, value) in placed.items()}
        for bar, placed in answer["orders"].items()
    }


@contextlib.contextmanager
def _job(source: str) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="tearsheet-") as folder:
        job = Path(folder)
        (job / "strategy.py").write_text(source, encoding="utf-8")
        yield job


def _execute(mode: str, job: Path, limits: Limits) -> tuple[dict[str, Any], str]:
    log_path = job / "output.log"
    environment = {name: os.environ[name] for name in _PASSED_THROUGH if name in os.environ}
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "tearsheet.engine.worker", mode, str(job)],
            cwd=job,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _supervise(process, limits)
        finally:
            # Also stops anything the strategy left running in the background.
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    with log_path.open("rb") as log:
        logs = log.read(_LOG_LIMIT).decode("utf-8", errors="replace")
    answer_path = job / "answer.json"
    if not answer_path.exists():
        raise errors.StrategyError(
            f"The strategy process stopped unexpectedly (exit code {process.returncode})\n"
            f"{logs[-2000:]}".strip()
        )
    answer: dict[str, Any] = json.loads(answer_path.read_text(encoding="utf-8"))
    if "error" in answer:
        kinds = {"LookAheadError": errors.LookAheadError, "StrategyError": errors.StrategyError}
        kind = kinds.get(answer["error"])
        if kind is None:
            raise errors.EngineError(answer["message"])
        raise kind(answer["message"], answer["line"])
    return answer, logs


def _supervise(process: subprocess.Popen[bytes], limits: Limits) -> None:
    deadline = time.monotonic() + limits.seconds
    while process.poll() is None:
        if limits.cancel is not None and limits.cancel.is_set():
            raise errors.CancelledError("The run was cancelled")
        if time.monotonic() > deadline:
            raise errors.LimitExceededError(
                f"The strategy was stopped after {limits.seconds:g} seconds"
            )
        if _memory_mb(process.pid) > limits.memory_mb:
            raise errors.LimitExceededError(
                f"The strategy was stopped for using more than {limits.memory_mb:g} MB of memory"
            )
        time.sleep(_POLL_SECONDS)


def _memory_mb(pid: int) -> float:
    total = 0
    with contextlib.suppress(psutil.Error):
        parent = psutil.Process(pid)
        for process in (parent, *parent.children(recursive=True)):
            with contextlib.suppress(psutil.Error):
                total += process.memory_info().rss
    return total / 1_000_000
