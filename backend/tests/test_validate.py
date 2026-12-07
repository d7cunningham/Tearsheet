"""Backtests and validations on a synthetic cache, above all that the holdout stays locked."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tearsheet.analytics.report import summary as backtest_summary
from tearsheet.analytics.validation import best_variant
from tearsheet.backtests import Request, Workspace, read_request, run_backtest
from tearsheet.data.errors import DataError
from tearsheet.data.membership import MEMBERS
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.results import list_results
from tearsheet.validate import WalkForward, add_checks, add_out_of_sample, run_validation
from tests.test_prices import price_frame

LOCK = date(2020, 1, 1)
PICK = """
from tearsheet.engine.strategy import Strategy

class Pick(Strategy):
    universe = ["AAA", "BBB"]
    warmup = 5
    ticker = "AAA"
    grid = {"ticker": ["AAA", "BBB"]}

    def on_bar(self, data, portfolio):
        portfolio.set_weights({self.ticker: 1.0})
"""
WALK = WalkForward(train_months=12, test_months=12)


def write(space: Workspace, ticker: str, returns: np.ndarray) -> None:
    prices = 100 * np.cumprod(1 + returns)
    space.cache.write_prices(ticker, price_frame(prices.tolist(), start="2014-01-01"))


@pytest.fixture
def space(tmp_path: Path) -> Workspace:
    """AAA does well until 2017 and badly after. BBB is the reverse. Prices run to mid 2021."""
    space = Workspace(tmp_path, LOCK)
    days = pd.bdate_range("2014-01-01", "2021-06-30")
    noise = np.random.default_rng(0).normal(0, 0.01, (len(days), 2))
    early = np.asarray(days < pd.Timestamp("2017-01-01"))
    write(space, "AAA", np.where(early, 0.002, -0.001) + noise[:, 0])
    write(space, "BBB", np.where(early, -0.001, 0.002) + noise[:, 1])
    return space


def request(**changes: object) -> Request:
    return replace(Request(source=PICK, benchmark="BBB"), **changes)  # type: ignore[arg-type]


def test_backtests_stop_before_the_holdout(space: Workspace) -> None:
    for end in (None, date(2021, 1, 1)):
        report, _ = run_backtest(space, request(end=end))
        assert report["end"] == "2019-12-31"
        assert report["warnings"] == ["No factor data: the risk-free rate is taken as zero."]
    with pytest.raises(DataError, match="kept for the out-of-sample test"):
        run_backtest(space, request(start=LOCK))
    with pytest.raises(DataError, match="after the end"):
        run_backtest(space, request(start=date(2018, 1, 1), end=date(2017, 1, 1)))
    assert space.log.holdout_uses() == []


def test_using_the_holdout_is_logged_and_flagged(space: Workspace) -> None:
    report, _ = run_backtest(space, request(holdout=True))
    assert report["start"] == "2020-01-01"
    assert "first out-of-sample test" in report["warnings"][0]
    again, _ = run_backtest(space, request(holdout=True))
    assert "test number 2" in again["warnings"][0]
    assert [use["strategy"] for use in space.log.holdout_uses()] == ["Pick", "Pick"]
    assert space.log.versions("Pick") == 0  # It isn't another attempt at finding a strategy.
    with pytest.raises(DataError, match="Leave out the dates"):
        run_backtest(space, request(holdout=True, end=date(2021, 1, 1)))


def test_a_crash_during_a_holdout_run_still_counts(space: Workspace) -> None:
    broken = PICK.replace("1.0}", "1 / 0}")
    with pytest.raises(Exception, match="ZeroDivisionError"):
        run_backtest(space, request(source=broken, holdout=True))
    assert len(space.log.holdout_uses()) == 1


def test_walk_forward_chooses_using_the_past_only(space: Workspace) -> None:
    report = run_validation(space, request(), WALK)
    walk = report["walk_forward"]
    folds = walk["folds"]
    picks = [fold["parameters"]["ticker"] for fold in folds]
    # Training on 2016 still favours AAA, so 2017 is traded with what turns out to be wrong.
    assert [fold["test_start"][:4] for fold in folds] == ["2015", "2016", "2017", "2018", "2019"]
    assert picks == ["AAA", "AAA", "AAA", "BBB", "BBB"]
    assert folds[2]["train_sharpe"] > 1
    assert folds[2]["test_sharpe"] < 0
    assert all(fold["train_end"] < fold["test_start"] for fold in folds)

    growth = np.prod([1 + fold["test_return"] for fold in folds])
    assert growth - 1 == pytest.approx(walk["metrics"]["total_return"])
    assert walk["series"]["benchmark"][0] == walk["series"]["equity"][0] == 100_000


def test_validation_never_depends_on_the_holdout(space: Workspace) -> None:
    """Replacing every locked price must leave the whole validation unchanged."""
    before = run_validation(space, request(), WALK)
    for ticker in ("AAA", "BBB"):
        prices = space.cache.read_prices([ticker]).drop(columns="ticker")
        locked = prices["date"] >= pd.Timestamp(LOCK)
        assert locked.sum() > 300
        prices.loc[locked, ["open", "high", "low", "close"]] *= 50
        space.cache.write_prices(ticker, prices)
    after = run_validation(space, request(), WALK)
    assert before | {"created": ""} == after | {"created": ""}


def test_earlier_folds_dont_depend_on_later_data(space: Workspace) -> None:
    whole = run_validation(space, request(), WALK)["walk_forward"]
    part = run_validation(space, request(end=date(2017, 12, 29)), WALK)["walk_forward"]
    days = len(part["series"]["dates"])
    assert whole["series"]["equity"][:days] == part["series"]["equity"]
    assert whole["folds"][:2] == part["folds"][:2]


def test_versions_tried_are_shown_with_the_probabilistic_sharpe(space: Workspace) -> None:
    run_backtest(space, request())  # The default version, which the grid then repeats.
    report = run_validation(space, request(), WALK)
    sure = report["probabilistic"]
    assert sure["versions"] == len(report["variants"]) == 2
    assert sure["sharpe"] == pytest.approx(report["metrics"]["sharpe"])
    assert sure["benchmark_sharpe"] == report["benchmark"]["metrics"]["sharpe"]
    # The benchmark did better, so it is less likely that the strategy beats it than zero.
    assert 0 < sure["benchmark_probability"] < 0.5 < sure["probability"] < 1
    tweaked = request(source=PICK.replace("1.0}", "0.9}"))
    assert run_validation(space, tweaked, WALK)["probabilistic"]["versions"] == 4


def test_the_result_is_repeated_at_other_costs(space: Workspace) -> None:
    switching = PICK.replace("{self.ticker: 1.0}", '{"AAA" if data.date.day % 2 else "BBB": 1.0}')
    paid = request(
        source=switching, config=BacktestConfig(costs=Costs(spread_bps=0, slippage_bps=5))
    )
    report = run_validation(space, paid, WALK)
    returns = {row["cost_bps"]: row["metrics"]["annual_return"] for row in report["costs"]}
    assert returns[5] == pytest.approx(report["metrics"]["annual_return"])
    assert sorted(returns.values(), reverse=True) == [returns[bps] for bps in sorted(returns)]
    assert returns[50] < returns[0] - 0.5


def test_holding_the_same_tickers_is_a_comparison(space: Workspace) -> None:
    report, _ = run_backtest(space, request())
    held = report["equal_weight"]["annual_return"]
    both = request(source=PICK.replace("{self.ticker: 1.0}", '{"AAA": 0.5, "BBB": 0.5}'))
    daily, _ = run_backtest(space, both)
    assert held == pytest.approx(daily["metrics"]["annual_return"], abs=0.01)
    alone = request(source=PICK.replace('"AAA", "BBB"]\n    warmup', '"AAA"]\n    warmup'))
    assert run_backtest(space, alone)[0]["equal_weight"] is None


def test_an_index_strategy_is_compared_with_the_members_of_the_day(space: Workspace) -> None:
    stays = {
        "ticker": ["AAA"], "cik": [0], "name": [""], "article": [""],
        "start": [pd.Timestamp("2000-01-01")], "end": [pd.NaT],
    }  # fmt: skip
    space.cache.write_frame(MEMBERS, pd.DataFrame(stays))
    source = PICK.replace("warmup = 5", 'warmup = 5\n    fundamentals = ["sp500_member"]')
    report, _ = run_backtest(space, request(source=source))
    # Only AAA was ever a member, so the comparison holds AAA alone, as the strategy does.
    held = report["equal_weight"]["annual_return"]
    assert held == pytest.approx(report["metrics"]["annual_return"], abs=0.005)


def test_validation_without_a_grid_or_enough_history(space: Workspace) -> None:
    plain = request(source=PICK.replace('grid = {"ticker": ["AAA", "BBB"]}', ""))
    report = run_validation(space, plain, WALK)
    assert report["walk_forward"] is None
    spread = report["bootstrap"]["series"]
    assert (spread["dates"][0], spread["dates"][-1]) == (report["start"], report["end"])
    assert spread["actual"][-1] == pytest.approx(
        100_000 * (1 + report["metrics"]["total_return"]), rel=1e-5
    )
    assert spread["low"][-1] < spread["middle"][-1] < spread["high"][-1]
    assert run_validation(space, request(), WalkForward(120, 12))["walk_forward"] is None
    with pytest.raises(DataError, match="at least 252"):
        run_validation(space, request(start=date(2019, 6, 1)), WALK)


def test_a_strategy_that_never_trades(space: Workspace) -> None:
    idle = request(source=PICK.replace("{self.ticker: 1.0}", "{}"))
    report = run_validation(space, idle, WALK)
    assert report["probabilistic"] is None
    assert report["walk_forward"]["metrics"]["sharpe"] is None
    assert best_variant(np.ones((10, 2)), np.zeros(10)) == 0


def save(space: Workspace, **changes: object) -> str:
    report, result = run_backtest(space, request(**changes))
    return space.reports.save(report, backtest_summary(report), result.trades)


def test_the_checks_become_part_of_the_backtest(space: Workspace) -> None:
    report, _ = run_backtest(space, request())
    add_checks(space, request(), report, WALK)
    checks = report["robustness"]
    assert checks["reason"] is None
    assert len(checks["variants"]) == 2
    assert "source" not in checks  # The report already has it.
    brief = backtest_summary(report)
    assert brief["walk_forward_sharpe"] == checks["walk_forward"]["metrics"]["sharpe"]
    assert brief["probabilistic_sharpe"] == checks["probabilistic"]["probability"]
    assert brief["out_of_sample_sharpe"] is None


def test_a_backtest_that_cannot_be_checked_is_still_a_backtest(space: Workspace) -> None:
    short = request(start=date(2019, 6, 1))
    report, _ = run_backtest(space, short)
    add_checks(space, short, report, WALK)
    assert "at least 252" in report["robustness"]["reason"]
    assert backtest_summary(report)["walk_forward_sharpe"] is None


def test_out_of_sample_repeats_the_saved_backtest(space: Workspace) -> None:
    """Code, settings and benchmark come from the report, and every look is counted."""
    config = BacktestConfig(costs=Costs(spread_bps=50))
    report, _ = run_backtest(space, request(config=config, start=date(2016, 1, 4)))
    again = read_request(report, holdout=True)
    assert (again.source, again.config, again.benchmark) == (PICK, config, "BBB")
    for looks in (1, 2):
        found, _ = run_backtest(space, again)
        add_out_of_sample(space, report, found)
        added = report["out_of_sample"]
        assert (added["start"], added["end"], added["looks"]) == ("2020-01-01", "2021-06-30", looks)
    # The backtest itself stays as it was.
    assert (report["start"], report["end"]) == ("2016-01-04", "2019-12-31")
    assert backtest_summary(report)["out_of_sample_sharpe"] == added["metrics"]["sharpe"]


def test_results_are_matched_by_logic_and_settings(space: Workspace) -> None:
    ids = [
        save(space),
        save(space, source=PICK + "# A comment\n"),
        save(space, source=PICK.replace("1.0}", "0.9}")),
        save(space, config=BacktestConfig(costs=Costs(spread_bps=50))),
    ]
    save(space, holdout=True)  # These used to be reports of their own.
    versions = {row["id"]: row["version"] for row in list_results(space)}
    assert set(versions) == set(ids)
    assert versions[ids[0]] == versions[ids[1]]
    assert len(set(versions.values())) == 3
    assert not any(row["saw_holdout"] for row in list_results(space))


def test_results_saved_before_versions_existed(space: Workspace) -> None:
    """Their version is worked out from the full report, and matches a new run."""
    early = replace(space, holdout_start=date(2030, 1, 1))
    report, result = run_backtest(early, request())
    version = report.pop("version")
    space.reports.save(report, backtest_summary(report | {"version": None}), result.trades)
    (row,) = list_results(space)
    assert row["version"] == version
    assert row["saw_holdout"]  # It ran to 2021, and the holdout starts in 2020.
