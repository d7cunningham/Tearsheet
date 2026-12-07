"""Plain file formats for passing markets and results between processes.

Pickle is avoided on purpose: loading a pickle written by strategy code would let that code
run in the parent process.
"""

import json
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.market import MARKET_FIELDS, Market
from tearsheet.engine.result import BacktestResult

_RESULT_ARRAYS = ("dates", "equity", "cash", "positions", "weights")


def write_market(market: Market, path: Path) -> None:
    """Save a market."""
    arrays = {name: getattr(market, name) for name in MARKET_FIELDS}
    if market.cash_rate is not None:
        arrays["cash_rate"] = market.cash_rate
    arrays |= {f"extra.{name}": values for name, values in market.extra.items()}
    np.savez(
        path,
        dates=market.dates,
        tickers=np.array(market.tickers, dtype=np.str_),
        first_bar=np.array(market.first_bar),
        **arrays,
    )


def read_market(path: Path) -> Market:
    """Load a market."""
    with np.load(path, allow_pickle=False) as saved:
        return Market(
            dates=saved["dates"],
            tickers=tuple(saved["tickers"].tolist()),
            first_bar=int(saved["first_bar"]),
            cash_rate=saved.get("cash_rate"),
            extra={n.removeprefix("extra."): saved[n] for n in saved if n.startswith("extra.")},
            **{name: saved[name] for name in MARKET_FIELDS},
        )


def write_config(config: BacktestConfig, path: Path) -> None:
    """Save backtest settings."""
    path.write_text(json.dumps(asdict(config)), encoding="utf-8")


def read_config(path: Path) -> BacktestConfig:
    """Load backtest settings."""
    return config_from(json.loads(path.read_text(encoding="utf-8")))


def config_from(settings: Mapping[str, object]) -> BacktestConfig:
    """Rebuild settings from the dictionary that reports store.

    Cash earned nothing in results from before there was a setting for it.
    """
    values = {"cash_interest": False} | dict(settings)
    costs = Costs(**values.pop("costs"))  # type: ignore[arg-type]
    return BacktestConfig(costs=costs, **values)  # type: ignore[arg-type]


def write_result(result: BacktestResult, path: Path) -> None:
    """Save a result."""
    trades: dict[str, Any] = {}
    for column in result.trades:
        values = result.trades[column].to_numpy()
        text = column in ("ticker", "reason")
        trades[f"trades.{column}"] = values.astype(np.str_) if text else values
    details = {
        "tickers": result.tickers,
        "financing": result.financing,
        "interest": result.interest,
        "config": asdict(result.config),
        "warnings": result.warnings,
        "open_orders": result.open_orders,
    }
    arrays: dict[str, Any] = {name: getattr(result, name) for name in _RESULT_ARRAYS}
    np.savez(path, details=np.array(json.dumps(details)), **arrays, **trades)


def read_result(path: Path, logs: str = "") -> BacktestResult:
    """Load a result."""
    with np.load(path, allow_pickle=False) as saved:
        details = json.loads(str(saved["details"]))
        columns = [name for name in saved if name.startswith("trades.")]
        trades = pd.DataFrame({n.removeprefix("trades."): saved[n] for n in columns})
        for column in ("ticker", "reason"):
            trades[column] = trades[column].astype(object)
        return BacktestResult(
            **{name: saved[name] for name in _RESULT_ARRAYS},
            tickers=tuple(details["tickers"]),
            trades=trades,
            financing=details["financing"],
            interest=details["interest"],
            config=config_from(details["config"]),
            warnings=tuple(details["warnings"]),
            open_orders=details["open_orders"],
            logs=logs,
        )
