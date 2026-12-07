"""Building engine markets from the cache."""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.data.loader import expand_universe, load_market, load_splits
from tearsheet.data.membership import MEMBERS
from tests.test_prices import price_frame


@pytest.fixture
def cache(tmp_path: Path) -> Cache:
    """OLD has 40 bars from 1 January 2024. NEW starts 5 bars later and stops after 10."""
    cache = Cache(tmp_path)
    cache.write_prices("OLD", price_frame([float(i) for i in range(1, 41)]))
    cache.write_prices("NEW", price_frame([50.0] * 10, start="2024-01-08"))
    return cache


def test_tickers_are_aligned_on_dates(cache: Cache) -> None:
    market = load_market(cache, ["NEW", "OLD"], start=date(2024, 1, 1))
    assert market.tickers == ("NEW", "OLD")
    assert len(market.dates) == 40
    assert np.isnan(market.close[:5, 0]).all()
    assert (market.close[5:15, 0] == 50).all()
    assert np.isnan(market.close[15:, 0]).all()
    # Days without a bar have no dividend and no split, not missing ones.
    assert (market.dividend == 0).all()
    assert (market.split == 1).all()


def test_default_start_waits_for_every_ticker_and_the_warmup(cache: Cache) -> None:
    market = load_market(cache, ["NEW", "OLD"], warmup=3)
    assert market.first_bar == 3
    assert str(market.dates[0]) == "2024-01-08"
    assert str(market.dates[market.first_bar]) == "2024-01-11"


def test_start_date_keeps_the_warmup_before_it(cache: Cache) -> None:
    market = load_market(cache, ["OLD"], start=date(2024, 1, 10), warmup=4)
    assert str(market.dates[market.first_bar]) == "2024-01-10"
    assert len(market.dates[: market.first_bar]) == 4


def test_start_is_pushed_back_if_there_is_too_little_history(cache: Cache) -> None:
    market = load_market(cache, ["OLD"], start=date(2024, 1, 2), warmup=5)
    assert str(market.dates[market.first_bar]) == "2024-01-08"


def test_weekend_start_moves_to_monday(cache: Cache) -> None:
    market = load_market(cache, ["OLD"], start=date(2024, 1, 6))
    assert str(market.dates[0]) == "2024-01-08"


def test_end_date_is_inclusive(cache: Cache) -> None:
    market = load_market(cache, ["OLD"], end=date(2024, 1, 10))
    assert str(market.dates[-1]) == "2024-01-10"


def test_recently_updated_tickers_do_not_make_others_look_delisted(cache: Cache) -> None:
    cache.write_prices("LATE", price_frame([5.0] * 37))  # Three bars behind OLD.
    market = load_market(cache, ["OLD", "LATE"])
    assert len(market.dates) == 37
    assert np.isfinite(market.close).all()


def test_splits(cache: Cache) -> None:
    frame = price_frame([10, 5, 5])
    frame.loc[1, "split"] = 2.0
    cache.write_prices("SPLIT", frame)
    assert load_splits(cache, "SPLIT") == [(date(2024, 1, 2), 2.0)]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"tickers": ["OLD", "old"]}, "duplicate"),
        ({"tickers": ["OLD"], "fundamentals": ["profit"]}, "Unknown fundamentals"),
        ({"tickers": ["OLD"], "end": date(2020, 1, 1)}, "no cached prices before"),
        ({"tickers": ["OLD", "NEW"], "end": date(2024, 1, 3)}, "Some tickers have no prices"),
        ({"tickers": ["OLD"], "start": date(2030, 1, 1)}, "enough price history"),
        ({"tickers": ["OLD"], "warmup": 40}, "enough price history"),
        ({"tickers": ["OLD"], "fundamentals": ["sp500_member"]}, "tearsheet members update"),
    ],
)
def test_bad_requests(cache: Cache, arguments: dict[str, object], message: str) -> None:
    with pytest.raises(DataError, match=message):
        load_market(cache, **arguments)  # type: ignore[arg-type]


def test_missing_financials_explain_what_to_run(cache: Cache) -> None:
    with pytest.raises(NotCachedError, match="tearsheet data update OLD"):
        load_market(cache, ["OLD"], fundamentals=["net_income"])


def test_tickers_the_sec_has_no_financials_for_get_none(cache: Cache) -> None:
    cache.write_without_financials({"OLD"})
    market = load_market(cache, ["OLD"], fundamentals=["net_income", "market_cap"])
    assert np.isnan(market.extra["net_income"]).all()
    assert np.isnan(market.extra["market_cap"]).all()


def test_index_membership_is_marked_on_each_day(cache: Cache) -> None:
    stays = {
        "ticker": ["OLD", "NEW", "OLD"], "cik": [0, 0, 0], "name": ["", "", ""],
        "article": ["", "", ""],
        "start": pd.to_datetime(["2024-01-05", "2024-01-10", "2024-02-12"]),
        "end": [pd.Timestamp("2024-01-20"), pd.NaT, pd.Timestamp("2024-02-14")],
    }  # fmt: skip
    cache.write_frame(MEMBERS, pd.DataFrame(stays))
    # No financials are needed for membership.
    market = load_market(
        cache, ["OLD", "NEW"], start=date(2024, 1, 1), fundamentals=["sp500_member"]
    )
    days = market.dates
    joined, left = days >= np.datetime64("2024-01-05"), days >= np.datetime64("2024-01-20")
    again = (days >= np.datetime64("2024-02-12")) & (days < np.datetime64("2024-02-14"))
    assert market.extra["sp500_member"][:, 0].tolist() == ((joined & ~left) | again).tolist()
    # A member is marked even on days without a price.
    assert (
        market.extra["sp500_member"][:, 1].tolist()
        == (days >= np.datetime64("2024-01-10")).tolist()
    )


def test_the_index_universe_is_every_member_with_prices(cache: Cache) -> None:
    def members(*rows: tuple[str, str, str | None]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "ticker": [row[0] for row in rows], "cik": 0, "name": "", "article": "",
                "start": pd.to_datetime([row[1] for row in rows]),
                "end": [pd.Timestamp(row[2]) if row[2] else pd.NaT for row in rows],
            }
        )  # fmt: skip

    with pytest.raises(DataError, match="tearsheet members update"):
        expand_universe(cache, ["sp500"], [], None, None)
    # OLD is a current member with prices, NEW a past one, and GONE a past one without prices.
    cache.write_frame(
        MEMBERS,
        members(
            ("OLD", "2024-01-01", None),
            ("NEW", "2024-01-01", "2024-01-15"),
            ("GONE", "2020-01-01", "2023-06-01"),
            ("LATER", "2025-01-01", None),
        ),
    )
    with pytest.raises(NotCachedError) as missing:
        expand_universe(cache, ["sp500"], [], None, None)
    assert missing.value.tickers == ("LATER",)

    # OLD's financials are stored, and NEW's aren't.
    cache.write_companies({"OLD": 1, "NEW": 2})
    filed = {"tag": ["NetIncomeLoss"], "unit": ["USD"], "start": [pd.Timestamp("2023-01-01")]}
    filed |= {"end": [pd.Timestamp("2023-12-31")], "value": [1.0]}
    cache.write_facts(1, pd.DataFrame(filed | {"filed": [pd.Timestamp("2024-03-05")]}))
    assert expand_universe(cache, ["sp500"], [], None, date(2024, 12, 31))[0] == ["OLD", "NEW"]
    found = expand_universe(cache, ["SPY", "sp500"], ["net_income"], None, date(2024, 12, 31))
    tickers, items, start, notes = found
    assert tickers == ["SPY", "OLD"]
    assert items == ["net_income", "sp500_member"]
    # With financials, trading waits for OLD's first filing, as NEW has none.
    assert start == date(2024, 4, 1)
    # An earlier start is moved to then, with a note.
    found = expand_universe(cache, ["sp500"], ["net_income"], date(2024, 1, 2), date(2024, 12, 31))
    assert found[2] == date(2024, 4, 1)
    assert (
        found[3][-1]
        == "Trading starts on 1 Apr 2024 instead, when most members' SEC financials begin."
    )
    # Without them, it waits for the first month start on which OLD and NEW both have prices.
    assert expand_universe(cache, ["sp500"], [], None, date(2024, 12, 31))[2] == date(2024, 2, 1)
    assert notes == [
        "2 past S&P 500 members have no prices or financials, as free data lacks most delisted "
        "companies. They are left out, so the result is somewhat too good."
    ]
    # A backtest that ends before a company joined doesn't need it.
    assert expand_universe(cache, ["sp500"], [], date(2024, 2, 1), date(2024, 12, 31))[0] == ["OLD"]
    # Other universes are left alone.
    assert expand_universe(cache, ["OLD"], [], None, None) == (["OLD"], [], None, [])


def test_market_cap_is_steady_through_a_split(cache: Cache) -> None:
    closes = [100.0] * 5 + [25.0] * 5
    frame = price_frame(closes, start="2024-03-04")
    frame.loc[5, "split"] = 4.0
    cache.write_prices("CO", frame)
    cache.write_companies({"CO": 1})
    facts = pd.DataFrame(
        {
            "tag": ["EntityCommonStockSharesOutstanding"],
            "unit": ["shares"],
            "start": [pd.NaT],
            "end": pd.to_datetime(["2024-01-31"]),
            "value": [1000.0],
            "filed": pd.to_datetime(["2024-02-15"]),
        }
    )
    cache.write_facts(1, facts)
    market = load_market(cache, ["CO"], fundamentals=["market_cap", "shares_outstanding"])
    assert (market.extra["market_cap"] == 100_000).all()
    assert market.extra["shares_outstanding"][:, 0].tolist() == [1000] * 5 + [4000] * 5


def test_default_start_waits_for_fundamentals(cache: Cache) -> None:
    cache.write_companies({"OLD": 1})
    facts = {
        "tag": ["Assets"], "unit": ["USD"], "start": [pd.NaT],
        "end": [pd.Timestamp("2023-12-31")], "value": [5.0], "filed": [pd.Timestamp("2024-01-15")],
    }  # fmt: skip
    cache.write_facts(1, pd.DataFrame(facts))
    # `revenue` is never reported, so it can't be waited for.
    market = load_market(cache, ["OLD"], warmup=2, fundamentals=["total_assets", "revenue"])
    assert str(market.dates[market.first_bar]) == "2024-01-16"
    assert market.first_bar == 2
