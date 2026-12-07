"""Forward tests: a frozen strategy, run on days that hadn't happened when it was frozen.

Starting a test copies the code and settings and logs their hash. After each trading day the
strategy decides, and the decision is logged before the next market open. The account is always
worked out from the log, never by asking the strategy again.

A decision fills at the first open after it was logged. If the computer was off for three days,
the orders from the first of them are three days late, just as they would be with real money.
"""

import contextlib
import fcntl
import hashlib
import math
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.metrics import TRADING_DAYS
from tearsheet.analytics.report import build_report, to_json
from tearsheet.backtests import Workspace, load_benchmark
from tearsheet.data.errors import DataError
from tearsheet.data.loader import INDEX, expand_universe, load_market
from tearsheet.data.membership import MEMBERS
from tearsheet.data.prices import NEW_YORK
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.errors import EngineError
from tearsheet.engine.market import Market
from tearsheet.engine.orders import Order, Placed, run_orders
from tearsheet.engine.result import BacktestResult
from tearsheet.engine.runner import Limits, decide_orders, describe_strategy
from tearsheet.engine.serialize import config_from
from tearsheet.ledger import Ledger, TamperedError
from tearsheet.reports import ReportStore, is_id, new_id
from tearsheet.research_log import result_version

MARKET_OPEN = time(9, 30)
_STALE = timedelta(days=6)  # Longer than any market holiday.
_REVISION = 0.005
_BAND = 1.645  # Covers 90% of a normal distribution.


class ForwardError(DataError):
    """A forward test can't be started or continued."""


@dataclass(frozen=True)
class ForwardTest:
    """One test, as read from its folder."""

    id: str
    source: str
    entries: list[dict[str, Any]]

    @property
    def start(self) -> dict[str, Any]:
        """The first entry, which holds everything that was frozen."""
        return self.entries[0]

    @property
    def days(self) -> list[dict[str, Any]]:
        """One entry per trading day, with the decision made at its close."""
        return [entry for entry in self.entries if entry["kind"] == "day"]

    @property
    def active(self) -> bool:
        """Whether it is still running."""
        return bool(self.entries[-1]["kind"] != "stop")

    @property
    def config(self) -> BacktestConfig:
        """The frozen settings."""
        return config_from(self.start["settings"])

    @property
    def tickers(self) -> list[str]:
        """Every ticker whose prices it needs."""
        return list(dict.fromkeys([*self.start["universe"], self.start["benchmark"]]))


class ForwardTests:
    """Starts, continues and reads the tests under the storage directory."""

    def __init__(self, space: Workspace) -> None:
        self._space = space
        self._root = space.storage / "forward"

    # Reading

    def ids(self) -> list[str]:
        """List the tests, newest first."""
        if not self._root.exists():
            return []
        return sorted((f.name for f in self._root.iterdir() if is_id(f.name)), reverse=True)

    def read(self, test_id: str) -> ForwardTest:
        """Load one test, checking that neither its log nor its code has changed."""
        folder = self._folder(test_id)
        entries = Ledger(folder / "log.jsonl").read()
        if not entries:
            raise TamperedError("The log is empty")
        source = (folder / "strategy.py").read_text(encoding="utf-8")
        if hashlib.sha256(source.encode()).hexdigest() != entries[0]["code"]:
            raise TamperedError("The frozen code was changed after the test started")
        return ForwardTest(test_id, source, entries)

    def exists(self, test_id: str) -> bool:
        """Whether there is a test with this ID."""
        return is_id(test_id) and (self._root / test_id).is_dir()

    def problem(self, test_id: str) -> str | None:
        """Return why the last update failed, if it did."""
        path = self._folder(test_id) / "problem.txt"
        return path.read_text(encoding="utf-8") if path.exists() else None

    # Writing

    def tickers_for(self, reports: ReportStore, report_id: str) -> list[str]:
        """Return the tickers that testing the strategy behind a report needs."""
        report = _read_report(reports, report_id)
        universe = list(describe_strategy(report["source"]).universe)
        if INDEX in universe:
            universe.remove(INDEX)
            if self._space.cache.has_frame(MEMBERS):
                members = self._space.cache.read_frame(MEMBERS)
                universe += members.loc[members["end"].isna(), "ticker"].tolist()
        return list(dict.fromkeys([*universe, _benchmark(report)]))

    def deploy(self, reports: ReportStore, report_id: str, now: datetime) -> str:
        """Freeze the strategy behind a saved report and start testing it. Returns the ID."""
        report = _read_report(reports, report_id)
        source, settings = report["source"], report["settings"]
        version = result_version(source, settings)
        for test in self._readable():
            if test.active and test.start["version"] == version:
                raise ForwardError("This exact strategy is already being forward-tested")
        info = describe_strategy(source)
        # Today's members are frozen with the strategy, so later changes to the index are missed.
        tickers, items, _, _ = expand_universe(
            self._space.cache, info.universe, info.fundamentals, None, None
        )
        market = load_market(self._space.cache, tickers, None, None, info.warmup, items)
        latest = market.dates[-1].astype(object)
        if now.astimezone(NEW_YORK).date() - latest > _STALE:
            raise ForwardError(f"The latest prices are from {latest}. Update the data first")

        metrics = report["metrics"]
        test_id = new_id(report["name"])
        partial = self._root / f".{test_id}"
        partial.mkdir(parents=True)
        try:
            (partial / "strategy.py").write_text(source, encoding="utf-8")
            Ledger(partial / "log.jsonl").append(
                "start",
                now,
                name=report["name"],
                code=hashlib.sha256(source.encode()).hexdigest(),
                version=version,
                settings=settings,
                universe=tickers,
                warmup=info.warmup,
                fundamentals=items,
                benchmark=_benchmark(report),
                first_day=latest.isoformat(),
                expected={
                    "report": report_id,
                    "start": report["start"],
                    "end": report["end"],
                    "annual_return": metrics["annual_return"],
                    "volatility": metrics["volatility"],
                    "sharpe": metrics["sharpe"],
                    "max_drawdown": metrics["max_drawdown"]["depth"],
                },
            )
            partial.rename(self._root / test_id)
        finally:
            shutil.rmtree(partial, ignore_errors=True)
        self._space.log.record_forward(test_id, report["name"])
        return test_id

    def update(self, test_id: str, now: datetime, limits: Limits | None = None) -> int:
        """Decide for every day since the last one logged. Returns how many there were."""
        problem = self._folder(test_id) / "problem.txt"
        with self._locked(test_id):
            try:
                added = self._update(test_id, now, limits)
            except (DataError, EngineError, TamperedError) as error:
                problem.write_text(str(error), encoding="utf-8")
                raise
            problem.unlink(missing_ok=True)
        return added

    def _update(self, test_id: str, now: datetime, limits: Limits | None) -> int:
        test = self.read(test_id)
        if not test.active:
            return 0
        market = self._market(test)
        logged = np.datetime64(test.days[-1]["day"]) if test.days else None
        since = (
            market.first_bar
            if logged is None
            else int(np.searchsorted(market.dates, logged, side="right"))
        )
        if since >= len(market.dates):
            return 0
        account = run_orders(_placed(test, market), market, test.config)
        decisions = decide_orders(test.source, market, account, since, limits)
        ledger = Ledger(self._folder(test_id) / "log.jsonl")
        for bar in range(since, len(market.dates)):
            orders = decisions.get(bar)
            ledger.append(
                "day",
                now,
                day=str(market.dates[bar]),
                equity=round(float(account.equity[bar - market.first_bar]), 2),
                prices={
                    ticker: float(price)
                    for ticker, price in zip(market.tickers, market.close[bar], strict=True)
                    if math.isfinite(price)
                },
                orders=orders and {t: [order.kind, order.value] for t, order in orders.items()},
            )
        return len(market.dates) - since

    def stop(self, test_id: str, now: datetime) -> None:
        """End a test for good. Its record stays."""
        with self._locked(test_id):
            if self.read(test_id).active:
                Ledger(self._folder(test_id) / "log.jsonl").append("stop", now)

    def delete(self, test_id: str) -> None:
        """Delete a test. The research log still shows that it was started."""
        folder = self._folder(test_id)
        doomed = self._root / f".deleted-{test_id}"
        folder.rename(doomed)
        shutil.rmtree(doomed)

    # Results

    def active_tests(self) -> list[ForwardTest]:
        """Return the tests that are still running. Damaged ones are left out."""
        return [test for test in self._readable() if test.active]

    def summary(self, test_id: str) -> dict[str, Any]:
        """Return the line shown in the list of tests."""
        try:
            test = self.read(test_id)
        except TamperedError as error:
            return {"id": test_id, "status": "altered", "problem": str(error)}
        days = test.days
        initial = test.start["settings"]["initial_cash"]
        equity = days[-1]["equity"] if days else initial
        return {
            "id": test_id,
            "name": test.start["name"],
            "version": test.start["version"],
            "status": "running" if test.active else "stopped",
            "started": test.start["time"],
            "last_day": days[-1]["day"] if days else None,
            "days": len(days),
            "equity": equity,
            "total_return": equity / initial - 1,
            "problem": self.problem(test_id),
        }

    def view(self, test_id: str) -> dict[str, Any]:
        """Return everything the page shows, as plain JSON data."""
        brief = self.summary(test_id)
        if brief["status"] == "altered":
            return brief
        test = self.read(test_id)
        market = self._market(test, date.fromisoformat(test.days[-1]["day"]) if test.days else None)
        placed = _placed(test, market)
        result = run_orders(placed, market, test.config)
        late = {batch.bar for batch in placed if batch.due > batch.bar + test.config.delay}
        dates = {str(day): bar for bar, day in enumerate(market.dates)}
        report = None
        if len(result.dates) > 1:
            cache = self._space.cache
            benchmark, missing = load_benchmark(cache, test.start["benchmark"], result.equity_curve)
            factors = cache.read_factors()
            notes = [*_revisions(test, market), *missing]
            name = test.start["name"]
            report = build_report(name, test.source, result, market, benchmark, factors, notes)
        waiting: dict[str, str] = {}
        for batch in placed:
            if batch.due >= len(market.dates):
                waiting |= {t: describe_order(order) for t, order in batch.orders.items()}
        held = dict(zip(market.tickers, result.positions[-1].tolist(), strict=True))
        view = brief | {
            "source": test.source,
            "code": test.start["code"],
            "head": test.entries[-1]["hash"],
            "entries": len(test.entries),
            "first_day": test.start["first_day"],
            "expected": test.start["expected"] | _expected(test, result),
            "report": report,
            "late": len(late),
            "waiting": {t: w for t, w in waiting.items() if held[t] or w != describe_order(_FLAT)},
            "decisions": [
                {
                    "day": day["day"],
                    "logged": day["time"],
                    "late": dates.get(day["day"]) in late,
                    "equity": day["equity"],
                    "orders": {
                        t: describe_order(Order(kind, value))
                        for t, (kind, value) in day["orders"].items()
                        if value
                    },
                    "hash": day["hash"],
                }
                for day in reversed(test.days)
                if day["orders"] is not None
            ][:100],
        }
        clean: dict[str, Any] = to_json(view)
        return clean

    # Internals

    def _folder(self, test_id: str) -> Path:
        if not self.exists(test_id):
            raise ForwardError("There is no forward test with this ID")
        return self._root / test_id

    def _readable(self) -> list[ForwardTest]:
        found = []
        for test_id in self.ids():
            with contextlib.suppress(TamperedError):
                found.append(self.read(test_id))
        return found

    def _market(self, test: ForwardTest, end: date | None = None) -> Market:
        start = test.start
        return load_market(
            self._space.cache,
            start["universe"],
            date.fromisoformat(start["first_day"]),
            end,
            start["warmup"],
            start["fundamentals"],
        )

    @contextlib.contextmanager
    def _locked(self, test_id: str) -> Iterator[None]:
        """Keep two updates from logging the same day twice."""
        with (self._folder(test_id) / ".lock").open("w") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield


def _read_report(reports: ReportStore, report_id: str) -> dict[str, Any]:
    report = reports.read(report_id)
    if report is None:
        raise ForwardError("There is no report with this ID")
    return report


def _benchmark(report: dict[str, Any]) -> str:
    return report["benchmark"]["ticker"] if report["benchmark"] else "SPY"


_FLAT = Order("weight", 0.0)


def describe_order(order: Order) -> str:
    """Put an order into words."""
    if order.kind == "shares":
        return f"{'buy' if order.value > 0 else 'sell'} {abs(order.value):g} shares"
    return f"move to {order.value:.1%} of the account" if order.value else "close the position"


def first_open_after(dates: np.ndarray, moment: datetime) -> int:
    """Return the first bar that opened after `moment`, or the number of bars if none has yet."""
    local = moment.astimezone(NEW_YORK)
    day = local.date() if local.time() < MARKET_OPEN else local.date() + timedelta(days=1)
    return int(np.searchsorted(dates, np.datetime64(day)))


def _placed(test: ForwardTest, market: Market) -> list[Placed]:
    """Find the bar on which each logged decision fills."""
    batches = []
    for entry in test.days:
        if entry["orders"] is None:
            continue
        bar = int(np.searchsorted(market.dates, np.datetime64(entry["day"]), side="right")) - 1
        logged = datetime.fromisoformat(entry["time"])
        due = max(bar + test.config.delay, first_open_after(market.dates, logged))
        orders = {ticker: Order(kind, value) for ticker, (kind, value) in entry["orders"].items()}
        batches.append(Placed(bar, due, orders))
    return batches


def _revisions(test: ForwardTest, market: Market) -> list[str]:
    """Point out prices that differ from what the strategy saw when it decided."""
    dates = pd.DatetimeIndex(market.dates)
    changed: dict[str, str] = {}
    for entry in test.days:
        row = dates.get_indexer(pd.DatetimeIndex([entry["day"]]))[0]
        for i, ticker in enumerate(market.tickers):
            then = entry["prices"].get(ticker)
            current = market.close[row, i] if row >= 0 else math.nan
            if then and abs(current / then - 1) > _REVISION:
                changed.setdefault(ticker, entry["day"])
    return [
        f"The price source has changed {ticker}'s close on {day} since it was logged. The account "
        f"uses the new price, and the decision stands."
        for ticker, day in changed.items()
    ]


def _expected(test: ForwardTest, result: BacktestResult) -> dict[str, Any]:
    """Return the range the account should stay in if the backtest was right.

    It assumes daily returns with the backtest's average and volatility, independent of each
    other. 90% of outcomes on any one day fall inside.
    """
    claim = test.start["expected"]
    days = np.arange(len(result.dates))
    drift = math.log(max(1e-9, 1 + claim["annual_return"])) / TRADING_DAYS * days
    spread = _BAND * claim["volatility"] * np.sqrt(days / TRADING_DAYS)
    initial = test.config.initial_cash
    return {
        "low": (initial * np.exp(drift - spread)).round(2).tolist(),
        "middle": (initial * np.exp(drift)).round(2).tolist(),
        "high": (initial * np.exp(drift + spread)).round(2).tolist(),
    }
