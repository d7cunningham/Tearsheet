"""The investibility score: percentiles, what was known when, reasons and the test on the past."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tearsheet.backtests import Workspace
from tearsheet.data.errors import DataError
from tearsheet.research.measures import fundamental_measures, read_figures
from tearsheet.research.panel import build_panel, published_tone
from tearsheet.research.quality import Check
from tearsheet.research.reasons import explain
from tearsheet.research.score import MEASURES, percentile_in, score, weights
from tearsheet.research.study import score_panel, trade
from tearsheet.scoreboard import Scoreboard
from tests.markets import make_market
from tests.test_fundamentals import HISTORY, company
from tests.universe import TICKERS, prices, quality, write_universe


def sorted_days(panel: pd.DataFrame) -> list[tuple[Any, pd.DataFrame]]:
    """Split a panel by day, newest first."""
    return sorted(panel.groupby("day"), key=lambda item: item[0], reverse=True)


# Adding up


def table(count: int = 10, **columns: list[float]) -> pd.DataFrame:
    """Companies in one sector that only differ in the given measures."""
    base = {measure.name: [1.0] * count for measure in MEASURES}
    return pd.DataFrame(base | columns).assign(sector="Technology", finance=False)


def test_percentiles_are_within_the_group() -> None:
    values = pd.DataFrame({"x": [1, 2, 3, 4, 5, 100, 200, 300, 400, 400]}, dtype=float)
    groups = pd.Series(["a"] * 5 + ["b"] * 5)
    assert percentile_in(values, groups)["x"].tolist() == [10, 30, 50, 70, 90, 10, 30, 50, 80, 80]
    few = pd.Series(["a"] * 6 + ["b"] * 4)
    assert percentile_in(values, few)["x"].isna().tolist() == [False] * 6 + [True] * 4


def test_score_is_the_weighted_average_of_its_components() -> None:
    rising = [float(i) for i in range(10)]
    found = score(table(return_12m=rising, return_6m=rising, debt_to_assets=rising), weights())
    assert found.parts["momentum"][9] == 95
    # Debt is better when low, and is one of three measures of health. The others are ties at 50.
    assert found.parts["health"][9] == pytest.approx((5 + 50 + 50) / 3)
    assert found.parts["quality"][9] == 50
    expected = 0.18 * (50 + 50 + 50 + 95 + 35) + 0.10 * 50
    assert found.total[9] == pytest.approx(expected)
    assert found.standing[9] == 95
    assert sum(weights().values()) == pytest.approx(1)


def test_missing_figures_pass_their_weight_on_or_prevent_a_score() -> None:
    data = table(return_12m=[float(i) for i in range(10)])
    data.loc[0, ["negative_words", "negative_change", "uncertainty_change"]] = np.nan
    # One of three isn't enough for a component.
    data.loc[0, ["earnings_yield", "cash_yield"]] = np.nan
    data.loc[1, [m.name for m in MEASURES if m.component in ("quality", "growth", "health")]] = (
        np.nan
    )
    found = score(data, weights())
    assert found.parts.loc[0, ["tone", "valuation"]].isna().all()
    assert found.total[0] == pytest.approx((50 + 50 + found.parts["momentum"][0] + 50) / 4)
    assert np.isnan(found.total[1])
    assert np.isfinite(found.total[2:]).all()


def test_banks_are_compared_on_their_own_measures() -> None:
    data = table(book_yield=[float(i) for i in range(10)], cash_yield=[float(i) for i in range(10)])
    assert score(data, weights()).percentiles["book_yield"].isna().all()
    banks = score(data.assign(finance=True), weights())
    assert banks.percentiles["cash_yield"].isna().all()
    assert banks.parts["valuation"][9] == pytest.approx((95 + 50) / 2)


def test_attention_only_counts_when_asked_for() -> None:
    data = table(attention_change=[float(i) for i in range(10)])
    assert score(data, weights()).total.nunique() == 1
    assert score(data, weights(attention=True)).total.is_monotonic_increasing


# What was known when


def test_figures_a_year_earlier_cover_the_same_months() -> None:
    source = company(
        *HISTORY,
        ("NetIncomeLoss", "USD", "2021-01-01", "2021-12-31", 90, "2022-02-15"),
        ("NetIncomeLoss", "USD", "2021-01-01", "2021-06-30", 35, "2021-08-01"),
    )
    before = source.earlier("net_income", date(2023, 8, 2))
    assert before is not None
    assert (before.value, before.period_end) == (90 + 40 - 35, date(2022, 6, 30))
    assert source.earlier("net_income", date(2023, 8, 2), years=3) is None


def test_ratios_that_would_mislead_are_left_out() -> None:
    rows = [
        ("NetIncomeLoss", "USD", "2023-01-01", "2023-12-31", -50.0, "2024-02-01"),
        ("Assets", "USD", None, "2023-12-31", 1000.0, "2024-02-01"),
        ("StockholdersEquity", "USD", None, "2023-12-31", -200.0, "2024-02-01"),
        ("LongTermDebtNoncurrent", "USD", None, "2023-12-31", 300.0, "2024-02-01"),
        # A year earlier it was an empty company, made for a merger.
        ("Assets", "USD", None, "2022-12-31", 1.0, "2023-02-01"),
        ("LongTermDebtNoncurrent", "USD", None, "2022-12-31", 1.0, "2023-02-01"),
        ("NetCashProvidedByUsedInOperatingActivities", "USD", "2023-01-01", "2023-12-31", 80.0,
         "2024-02-01"),
    ]  # fmt: skip
    found = fundamental_measures(read_figures(company(*rows), date(2024, 3, 1)), 500.0)
    assert found["earnings_yield"] == -0.1  # A loss is a fact, and ranks low.
    assert found["return_on_equity"] is None  # Dividing two negatives would look like a profit.
    assert found["debt_to_assets"] == 0.3
    assert found["debt_change"] is None
    assert found["revenue_growth"] is None
    assert found["cash_yield"] is None  # Its capital spending isn't known, and won't be zero.


def test_the_past_is_scored_without_knowing_the_future(tmp_path: Path) -> None:
    """Measures of a day are the same whether or not later data exists."""
    days = [date(2014, 1, 2), date(2015, 2, 2)]
    later = write_universe(tmp_path / "later", "2016-06-30")
    then = write_universe(tmp_path / "then", "2015-02-02")
    full = build_panel(later, days, published_tone(later))
    short = build_panel(then, days, published_tone(then))
    pd.testing.assert_frame_equal(full, short)
    assert len(full) == 2 * len(TICKERS)
    assert full["attention_change"].notna().sum() == len(TICKERS)  # The shops, on both days.
    assert full["return_12m"].notna().all()


def test_a_report_counts_from_the_day_after_it_is_filed(tmp_path: Path) -> None:
    cache = write_universe(tmp_path)
    days = [date(2015, 2, 2), date(2015, 1, 30)]
    panel = build_panel(cache, days, published_tone(cache))
    # The annual report came out on Sunday, 1 February.
    after, before = (group["negative_words"].to_numpy() for _, group in sorted_days(panel))
    assert (after != before).mean() > 0.8


def test_a_ticker_that_passed_to_a_tiny_company_is_left_out(tmp_path: Path) -> None:
    cache = write_universe(tmp_path)
    cheap = prices("T3", "2016-06-30")
    cheap[["open", "high", "low", "close"]] /= 1000
    cache.write_prices("T3", cheap)
    panel = build_panel(cache, [date(2014, 1, 2)], published_tone(cache))
    assert set(TICKERS) - set(panel["ticker"]) == {"T3"}


# Reasons


def test_reasons_use_the_companys_own_figures() -> None:
    values = {"return_on_equity": 0.31, "debt_to_assets": 0.62, "cash_backing": 0.4}
    places = {"return_on_equity": 92.0, "debt_to_assets": 8.0, "cash_backing": 50.0}
    middles = {"return_on_equity": 0.1, "debt_to_assets": None}
    checks = [Check("Inventory", "flag", ""), Check("Accruals", "ok", "")]
    good, bad = explain(values, places, middles, [], [0.3, 0.4, 0.5, 0.62], checks)
    assert good == ["Return on equity of 31.0%, against a peer median of 10.0%."]
    assert bad == [
        "Debt to assets of 62.0%.",
        "Debt to assets has risen 3 years in a row, from 30% to 62%.",
        "Flagged by the earnings quality checks: inventory.",
    ]


# The test on the past


def test_portfolio_holds_the_chosen_companies_from_the_next_day() -> None:
    close = np.full((45, 3), 10.0)
    close[3:, 0] = 20.0  # Doubles after the purchase at the open of the second day.
    close[30:, 2] = 1.0  # Never held.
    market = make_market(close)
    chosen = pd.DataFrame({"day": pd.to_datetime([market.dates[0]] * 2), "ticker": ["A", "B"]})
    curve = trade(chosen, market).equity_curve
    assert curve.iloc[10] == pytest.approx(150_000, rel=1e-3)
    # Nothing is chosen in February, so it sells everything.
    assert trade(chosen, market).positions[-1].sum() == 0


def test_study_finds_a_link_that_exists_and_none_that_does_not(tmp_path: Path) -> None:
    found = {}
    for name, drift in (("linked", 0.002), ("random", 0.0)):
        write_universe(tmp_path / name, "2016-06-30", drift)
        board = Scoreboard(Workspace(tmp_path / name, date(2016, 1, 1)))
        with pytest.raises(DataError, match="Download the score data first"):
            board.study(datetime(2016, 7, 1, tzinfo=UTC))
        (tmp_path / name / "score" / "latest.parquet").touch()
        board.study(datetime(2016, 7, 1, tzinfo=UTC))
        study = board.overview()["study"]
        assert study is not None
        found[name] = study
    linked, random = found["linked"], found["random"]
    # The holdout begins in 2016, and nothing from then on is used.
    assert (linked["start"], linked["end"]) == ("2012-01-02", "2015-12-31")
    returns = {row["name"]: row["annual_return"] for row in linked["groups"]}
    assert returns["Top fifth"] > returns["All scored"] > returns["Bottom fifth"]
    assert returns["SPY"] == 0
    assert linked["spread"]["t_stat"] > 3
    assert abs(random["spread"]["t_stat"]) < 3
    whole = linked["components"][0]
    assert whole["label"] == "Whole score"
    assert whole["correlation"] > 0.1
    assert [row["name"].split(",")[0] for row in linked["variants"]] == [
        "All companies",
        "All companies",
        "Consumer companies",
        "Consumer companies",
    ]
    # One member was taken over, and has no data.
    assert linked["coverage"][0] == {"year": 2012, "members": 31, "scored": 30}
    assert linked["coverage"][-1] == {"year": 2015, "members": 30, "scored": 30}


def test_holdout_is_separate_and_logged(tmp_path: Path) -> None:
    write_universe(tmp_path)
    (tmp_path / "score" / "latest.parquet").touch()
    space = Workspace(tmp_path, date(2015, 1, 1))
    Scoreboard(space).study(datetime(2016, 7, 1, tzinfo=UTC), holdout=True)
    overview = Scoreboard(space).overview()
    assert overview["study"] is None
    assert overview["holdout"]["start"] == "2015-01-01"
    assert len(space.log.holdout_uses()) == 1


def test_scores_of_a_day_do_not_depend_on_other_days(tmp_path: Path) -> None:
    cache = write_universe(tmp_path)
    days = [date(2014, 1, 2), date(2015, 1, 2)]
    panel = build_panel(cache, days, published_tone(cache))
    both = score_panel(panel, weights())["total"]
    first = panel[panel["day"] == pd.Timestamp(days[0])]
    pd.testing.assert_series_equal(both[first.index], score_panel(first, weights())["total"])
    best = both.groupby(panel["ticker"]).mean()
    assert np.corrcoef(best[TICKERS], [quality(t) for t in TICKERS])[0, 1] > 0.7
