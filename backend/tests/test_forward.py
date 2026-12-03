"""Forward tests, the daily routine that drives them, and the log that can't be edited."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tearsheet.analytics.report import summary
from tearsheet.backtests import Request, Workspace, run_backtest
from tearsheet.daily import Scheduler, is_behind, latest_session, needed_tickers, run_daily
from tearsheet.data.errors import ProviderError
from tearsheet.forward import ForwardError, ForwardTests
from tearsheet.ledger import Ledger, TamperedError
from tests.test_prices import price_frame

SOURCE = """
from tearsheet.engine.strategy import Strategy

class Switch(Strategy):
    universe = ["AAA"]

    def on_bar(self, data, portfolio):
        portfolio.set_weights({"AAA": 0.25 if portfolio.positions else 0.5})
"""

# 60 weekdays from Monday 1 January 2024, so the last is Friday 22 March.
CLOSES = (100 + np.arange(60) * 0.5).tolist()
DATES = price_frame(CLOSES)["date"]


class Exchange:
    """A price source that knows everything up to a given number of days."""

    def __init__(self, days: int) -> None:
        self.days = days

    def fetch(self, ticker: str) -> pd.DataFrame:
        return price_frame(CLOSES[: self.days])


def evening(bar: int) -> datetime:
    """6 pm in New York, after the close of a bar."""
    return datetime.combine(DATES[bar].date(), datetime.min.time(), UTC).replace(hour=23)


@pytest.fixture
def space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    monkeypatch.setattr("tearsheet.daily.update_factors", lambda _: None)
    space = Workspace(tmp_path, date(2025, 1, 1))
    space.cache.write_prices("AAA", price_frame(CLOSES[:40]))
    return space


def deploy(space: Workspace, now: datetime) -> str:
    report, result = run_backtest(space, Request(SOURCE, benchmark="AAA"))
    report_id = space.reports.save(report, summary(report), result.trades)
    tests = ForwardTests(space)
    test_id = tests.deploy(space.reports, report_id, now)
    tests.update(test_id, now)
    return test_id


def advance(space: Workspace, bar: int, now: datetime | None = None) -> None:
    run_daily(space, Exchange(bar + 1), None, lambda: now or evening(bar))


def test_decides_each_day_and_fills_at_the_next_open(space: Workspace) -> None:
    test_id = deploy(space, evening(39))
    tests = ForwardTests(space)
    assert tests.view(test_id)["waiting"] == {"AAA": "move to 50.0% of the account"}
    for bar in (40, 41, 42):
        advance(space, bar)
    view = tests.view(test_id)
    assert view["days"] == 4
    assert view["late"] == 0
    # Bought on bar 40 as decided on bar 39, then cut to a quarter on bar 41.
    trades = view["report"]["recent_trades"][::-1]
    assert [t["date"] for t in trades[:2]] == [str(DATES[b].date()) for b in (40, 41)]
    assert [t["shares"] > 0 for t in trades[:2]] == [True, False]
    expected = view["expected"]
    assert expected["low"][0] == expected["high"][0] == 100_000
    assert expected["low"][3] < expected["middle"][3] < expected["high"][3]
    # The same day again changes nothing.
    advance(space, 42)
    assert tests.summary(test_id)["days"] == 4


def test_missed_days_are_logged_late_and_filled_late(space: Workspace) -> None:
    test_id = deploy(space, evening(39))
    advance(space, 43)  # The computer was off for bars 40 to 42.
    tests = ForwardTests(space)
    assert tests.summary(test_id)["days"] == 5
    advance(space, 44)
    view = tests.view(test_id)
    assert view["late"] == 3
    # Bar 40 filled on time. Nothing decided on bars 40 to 42 could trade before bar 44.
    assert {t["date"] for t in view["report"]["recent_trades"]} == {
        str(DATES[b].date()) for b in (40, 44)
    }


def test_a_decision_logged_after_the_open_waits_for_the_next(space: Workspace) -> None:
    morning = datetime.combine(DATES[40].date(), datetime.min.time(), UTC).replace(hour=15)
    test_id = deploy(space, morning)
    advance(space, 41)
    trades = ForwardTests(space).view(test_id)["report"]["recent_trades"]
    assert [t["date"] for t in trades] == [str(DATES[41].date())]


def test_past_decisions_stand_when_prices_are_revised(space: Workspace) -> None:
    test_id = deploy(space, evening(39))
    advance(space, 40)
    tests = ForwardTests(space)
    before = tests.read(test_id).entries
    revised = price_frame(CLOSES[:42])
    revised.loc[40, ["open", "high", "low", "close"]] = 60.0
    space.cache.write_prices("AAA", revised)
    tests.update(test_id, evening(41))
    assert tests.read(test_id).entries[: len(before)] == before
    assert "changed AAA's close" in tests.view(test_id)["report"]["warnings"][0]


@pytest.mark.parametrize("file", ["log.jsonl", "strategy.py"])
def test_editing_the_record_shows(space: Workspace, file: str) -> None:
    test_id = deploy(space, evening(39))
    path = space.storage / "forward" / test_id / file
    path.write_text(path.read_text().replace("0.5", "0.9"))
    tests = ForwardTests(space)
    assert tests.summary(test_id)["status"] == "altered"
    assert tests.view(test_id)["status"] == "altered"
    with pytest.raises(TamperedError):
        tests.update(test_id, evening(40))
    assert tests.active_tests() == []


def test_log_detects_every_kind_of_edit(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    ledger = Ledger(path)
    for number in range(4):
        ledger.append("day", evening(number), value=number)
    lines = path.read_text().splitlines()
    assert [entry["value"] for entry in ledger.read()] == [0, 1, 2, 3]
    edited = json.dumps(json.loads(lines[1]) | {"value": 9})
    for changed in (
        [lines[0], edited, *lines[2:]],
        [lines[0], *lines[2:]],
        [lines[0], lines[2], lines[1], lines[3]],
        [*lines[:3], lines[3][:20]],
    ):
        path.write_text("\n".join(changed) + "\n")
        with pytest.raises(TamperedError):
            ledger.read()


def test_stopping_deleting_and_starting_twice(space: Workspace) -> None:
    test_id = deploy(space, evening(39))
    with pytest.raises(ForwardError, match="already"):
        deploy(space, evening(39))
    tests = ForwardTests(space)
    tests.stop(test_id, evening(39))
    with pytest.raises(ForwardError, match="Update the data"):
        deploy(space, evening(55))
    advance(space, 41)
    assert tests.summary(test_id)["status"] == "stopped"
    assert tests.summary(test_id)["days"] == 1
    assert needed_tickers(space) == []
    tests.delete(test_id)
    assert tests.ids() == []
    assert [row["id"] for row in space.log.forward_tests()] == [test_id]


def test_failures_are_kept_until_the_next_success(
    space: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_id = deploy(space, evening(39))
    tests = ForwardTests(space)

    def fail(*_: object) -> None:
        raise ProviderError("broken")

    with monkeypatch.context() as patch:
        patch.setattr("tearsheet.forward.decide_orders", fail)
        updates = run_daily(space, Exchange(41), None, lambda: evening(40))
    assert [update.ok for update in updates if update] == [True, False]
    assert tests.summary(test_id)["problem"] == "broken"
    advance(space, 40)
    assert tests.summary(test_id)["problem"] is None


# The scheduler


def test_latest_session_skips_weekends_and_unfinished_days() -> None:
    friday = date(2024, 3, 22)
    assert latest_session(datetime(2024, 3, 22, 22, tzinfo=UTC)) == friday
    assert latest_session(datetime(2024, 3, 22, 18, tzinfo=UTC)) == date(2024, 3, 21)
    assert latest_session(datetime(2024, 3, 25, 12, tzinfo=UTC)) == friday


def test_runs_once_per_close_and_retries_hourly(space: Workspace) -> None:
    deploy(space, evening(39))
    started: list[int] = []
    scheduler = Scheduler(lambda now: is_behind(space, now), lambda: started.append(1))
    assert not scheduler.look(evening(39))
    assert scheduler.look(evening(40))
    assert not scheduler.look(evening(40).replace(minute=30))  # The prices weren't there yet.
    assert scheduler.look(evening(40).replace(hour=0, day=evening(40).day + 1, minute=5))
    advance(space, 40)
    assert not scheduler.look(evening(40).replace(hour=3, day=evening(40).day + 1))
    assert len(started) == 2
