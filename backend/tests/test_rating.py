"""The price target and the rating that follows from it."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from tearsheet.data.cache import Cache
from tearsheet.research.financials import load_financials
from tearsheet.research.opinion import STREET
from tearsheet.research.rating import OUTPERFORM, PARTS, PEER_PERFORM, UNDERPERFORM, decide, rate
from tearsheet.research.target import (
    Inputs,
    Method,
    OwnMultiples,
    Target,
    own_multiples,
    set_target,
)
from tests.universe import TICKERS, quality, write_universe

# The target

INPUTS = Inputs(
    price=100.0,
    dividend_yield=0.02,
    cost_of_equity=0.10,
    street={"eps_this_year": 5.0, "eps_next_year": 6.0},
    peers=[(80.0, {"eps_next_year": 4.0}), (50.0, {"eps_next_year": 5.0}),
           (60.0, {"eps_next_year": 4.0}), (10.0, {"eps_next_year": -1.0}), (10.0, None)],
    comps={"implied": [{"multiple": name, "price": price} for name, price in
                       (("P/E", 70.0), ("EV/EBITDA", 110.0), ("P/B", 50.0), ("P/S", 40.0))]},
    cash_flow_value=100.0,
    past_growth=0.5,
)  # fmt: skip
CHEAP = OwnMultiples("P/E", now=20.0, usual=25.0)


def test_target_by_hand() -> None:
    target = set_target(INPUTS, CHEAP)
    assert target is not None
    own, similar, cash = target.methods
    assert own.value == pytest.approx(100 * 25 / 20 * 1.2)  # Earnings grow from 5 to 6.
    # 15 times next year's earnings is 90, and 110 comes from EV/EBITDA. Both a year on.
    assert similar.value == pytest.approx(100 * 1.08)
    assert "forward P/E of 15.0x and EV/EBITDA" in similar.detail
    assert cash.value == pytest.approx(108)
    fair = (0.40 * 150 + 0.15 * 108 + 0.25 * 108) / 0.80  # Without any opinions.
    assert target.fair_value == pytest.approx(fair)
    # Half of the way from where the price would be anyway.
    assert target.price == pytest.approx((108 + fair) / 2)
    assert [target.low, target.high] == pytest.approx([108, 150])


def test_missing_methods_pass_their_weight_on() -> None:
    target = set_target(replace(INPUTS, cash_flow_value=None), CHEAP)
    assert target is not None
    assert [method.weight for method in target.methods] == pytest.approx([0.40 / 0.55, 0.15 / 0.55])
    # One that says the shares are worth less than nothing isn't used either.
    negative = set_target(replace(INPUTS, cash_flow_value=-20.0), CHEAP)
    assert negative == target
    nothing = replace(INPUTS, cash_flow_value=None, comps={"implied": []}, peers=[])
    assert set_target(nothing, None) is None


def test_opinions_count_a_little() -> None:
    street = {**(INPUTS.street or {}), "target": 140.0, "analysts": 12}
    inputs = replace(INPUTS, street=street, news=75.0)
    target = set_target(inputs, CHEAP)
    assert target is not None
    assert [m.weight for m in target.methods] == pytest.approx([0.40, 0.15, 0.25, 0.15, 0.05])
    analysts, news = target.methods[3:]
    assert analysts.value == 140
    assert news.value == pytest.approx(108 * 1.1)  # Halfway from neutral to the best score.
    fair = 0.40 * 150 + 0.15 * 108 + 0.25 * 108 + 0.15 * 140 + 0.05 * 108 * 1.1
    assert target.fair_value == pytest.approx(fair)

    # Opinions don't take over the weight of a valuation, and aren't enough for a target.
    bank = set_target(replace(inputs, cash_flow_value=None), CHEAP)
    assert bank is not None
    assert [m.weight for m in bank.methods[2:]] == pytest.approx([0.15, 0.05])
    assert sum(m.weight for m in bank.methods) == pytest.approx(1)
    nothing = replace(inputs, cash_flow_value=None, comps={"implied": []}, peers=[])
    assert set_target(nothing, None) is None
    # Two analysts aren't a consensus.
    few = set_target(replace(inputs, street=street | {"analysts": 2}), CHEAP)
    assert few is not None
    assert [m.name for m in few.methods[3:]] == ["News sentiment"]


@pytest.mark.parametrize(("usual", "reached"), [(29.0, 29.0), (80.0, 30.0), (4.0, 10.0)])
def test_multiple_moves_back_by_half_at_most(usual: float, reached: float) -> None:
    target = set_target(INPUTS, OwnMultiples("P/E", now=20.0, usual=usual))
    assert target is not None
    own = target.methods[0]
    assert own.value == pytest.approx(100 * reached / 20 * 1.2)
    assert ("limit" in own.detail) == (usual != reached)
    assert f"median of {usual:.1f}x" in own.detail


def test_without_forecasts_past_growth_is_used_within_limits() -> None:
    sales = OwnMultiples("P/S", now=2.0, usual=2.0)

    def own(**changes: Any) -> Method:  # noqa: ANN401
        target = set_target(replace(INPUTS, **changes), sales)
        assert target is not None
        return target.methods[0]

    forecast = {"estimates": [{"period": "Next year", "revenue_growth": 0.1}]}
    assert own(street=forecast).value == pytest.approx(110)
    assert own(street=None, past_growth=0.2).value == pytest.approx(120)
    assert own(street=None, past_growth=9.0).value == pytest.approx(150)
    assert own(street=None, past_growth=None).value == pytest.approx(100)


def test_peers_without_forecasts_or_profits() -> None:
    def similar(finance: bool = False, **changes: Any) -> Method:  # noqa: ANN401
        target = set_target(replace(INPUTS, **changes), None, finance)
        assert target is not None
        return target.methods[0]

    assert similar(peers=INPUTS.peers[:2]).value == pytest.approx((70 + 110) / 2 * 1.08)
    assert similar(finance=True).value == pytest.approx((90 + 50) / 2 * 1.08)
    sales_only = {"implied": [{"multiple": "P/S", "price": 40.0}]}
    assert similar(street=None, comps=sales_only).value == pytest.approx(40 * 1.08)


def test_own_multiple_compares_with_five_years(tmp_path: Path) -> None:
    cache = write_universe(tmp_path, "2016-06-30")
    ticker, day = TICKERS[3], date(2016, 6, 30)
    before = own_multiples(cache, ticker, day)
    assert before is not None
    # The price falls by a tenth on the last day, and the usual multiple hardly notices.
    prices = cache.read_prices([ticker]).drop(columns="ticker")
    prices.loc[prices.index[-1:], ["open", "high", "low", "close"]] *= 0.9
    cache.write_prices(ticker, prices)
    after = own_multiples(cache, ticker, day)
    assert after is not None
    assert after.name == before.name
    assert after.now == pytest.approx(before.now * 0.9, rel=1e-3)
    assert after.usual == pytest.approx(before.usual, rel=0.05)
    assert own_multiples(cache, ticker, date(2010, 6, 30)) is None  # Too little history.


# The rating


@pytest.mark.parametrize(
    ("score", "expected", "rating", "held_back"),
    [
        (60, 0.20, OUTPERFORM, False),
        (59.9, 0.20, PEER_PERFORM, False),
        (40.1, -0.1, PEER_PERFORM, False),
        (40, -0.1, UNDERPERFORM, False),
        (75, -0.05, PEER_PERFORM, True),
        (30, 0.15, PEER_PERFORM, True),
    ],
)
def test_thresholds(score: float, expected: float, rating: str, held_back: bool) -> None:
    found, reason = decide(score, expected, 0.10)
    assert (found, reason is not None) == (rating, held_back)


def rated(
    cache: Cache, ticker: str, target: float | None = 100.0, news: float | None = None
) -> dict[str, Any]:
    """Rate a company whose price is 100 against ten others."""
    day = date(2016, 6, 30)
    names = [ticker, *[t for t in TICKERS if t != ticker and int(t[1:]) % 3 == 0]]
    return rate(
        cache,
        ticker,
        dict.fromkeys(names, 100.0),
        load_financials(cache, ticker, day),
        [],
        None if target is None else Target(target, target, [Method("M", "", 1.0, target)]),
        cost_of_equity=0.10,
        dividend_yield=0.02,
        news=news,
        finance=False,
        today=day,
    )


@pytest.fixture(scope="module")
def cache(tmp_path_factory: pytest.TempPathFactory) -> Cache:
    cache = write_universe(tmp_path_factory.mktemp("universe"), "2016-06-30")
    for ticker in TICKERS:
        good = quality(ticker)
        cache.write_opinion(
            STREET,
            ticker,
            {"analysts": 5, "rating": 3 - good, "target": 100 + 50 * good,
             "eps_revised_from": 1.0, "eps_revised_to": 1 + good},
        )  # fmt: skip
    return cache


def test_rating_adds_up(cache: Cache) -> None:
    best = max(TICKERS, key=quality)
    found = rated(cache, best, target=120.0, news=80.0)
    parts = {part["name"]: part for part in found["components"]}
    assert sum(part["weight"] for part in parts.values()) == pytest.approx(1)
    assert found["score"] == pytest.approx(
        sum(part["weight"] * part["score"] for part in parts.values())
    )
    # A return of 22% is 12 points more than required, at two points each.
    assert parts["valuation"]["score"] == pytest.approx(50 + 24)
    assert parts["news"]["score"] == 80
    assert parts["street"]["score"] > 90
    assert parts["growth"]["score"] > 90
    assert found["rating"] == OUTPERFORM
    rating = next(m for m in found["measures"] if m["name"] == "rating")
    assert rating["value"] == 2  # A low number is the better rating, and ranks high.
    assert rating["percentile"] > 90

    worst = rated(cache, min(TICKERS, key=quality), target=80.0)
    assert worst["rating"] == UNDERPERFORM
    assert worst["weaknesses"]


def test_news_moves_the_score_by_its_weight(cache: Cache) -> None:
    ticker = TICKERS[5]
    good, bad = (rated(cache, ticker, news=score)["score"] for score in (100.0, 0.0))
    assert good - bad == pytest.approx(10)
    without = rated(cache, ticker)
    weights = {part["name"]: part["weight"] for part in without["components"]}
    assert weights["news"] == 0
    assert weights["valuation"] == pytest.approx(0.3 / 0.9)
    assert sum(part.weight for part in PARTS) == pytest.approx(1)


def test_companies_that_cannot_be_rated(cache: Cache) -> None:
    assert "no target" in rated(cache, TICKERS[0], target=None)["reason"]
    few = rate(
        cache, TICKERS[0], {TICKERS[0]: 100.0, TICKERS[1]: 100.0},
        load_financials(cache, TICKERS[0], date(2016, 6, 30)), [],
        Target(100, 100, [Method("M", "", 1.0, 100.0)]), 0.1, 0.0, None, False, date(2016, 6, 30),
    )  # fmt: skip
    assert "Too few similar companies" in few["reason"]
