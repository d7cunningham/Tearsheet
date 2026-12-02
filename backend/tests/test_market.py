"""Market validation and price adjustment."""

from dataclasses import replace

import numpy as np
import pytest

from tearsheet.engine.errors import EngineError
from tests.markets import make_market, random_market


def test_split_and_dividend_on_the_same_day() -> None:
    # $100 before. A 2-for-1 split makes that $50, then a $1 dividend on the new shares
    # leaves $49. Total return is zero.
    market = make_market(close=[[100], [49]], split={(1, 0): 2.0}, dividend={(1, 0): 1.0})
    index = (market.close * market.return_factor)[:, 0]
    assert index.tolist() == pytest.approx([100, 100])


def test_reverse_split() -> None:
    market = make_market(close=[[1], [10]], split={(1, 0): 0.1})
    assert (market.close * market.return_factor)[:, 0].tolist() == pytest.approx([1, 1])


def test_return_index_bridges_missing_days() -> None:
    market = make_market(close=[[100], [np.nan], [99]], dividend={(2, 0): 1.0})
    index = (market.close * market.return_factor)[:, 0]
    assert index[2] == pytest.approx(100)


def test_return_factor_uses_no_future_data() -> None:
    market = random_market(5)
    for cut in (30, 150, 299):
        np.testing.assert_array_equal(
            market.truncate(cut).return_factor, market.return_factor[:cut]
        )


def test_truncate_shortens_everything() -> None:
    market = replace(random_market(5), extra={"score": np.ones((300, 4))})
    short = market.truncate(40)
    assert len(short.dates) == 40
    assert short.extra["score"].shape == (40, 4)


def test_impossible_dividend_is_reported() -> None:
    market = make_market(close=[[10], [10]], dividend={(1, 0): 12.0})
    with pytest.raises(EngineError, match="A: the dividend on 2024-01-02"):
        _ = market.return_factor


def test_unknown_field_lists_the_options() -> None:
    with pytest.raises(EngineError, match="Available: open, high"):
        make_market(close=[[10]]).window("vwap", 0, 1, None)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tickers": ("A", "A")}, "duplicate"),
        ({"tickers": ()}, "no data"),
        ({"first_bar": 2}, "first_bar"),
        ({"open": np.ones((1, 1))}, "open has the wrong shape"),
        ({"extra": {"score": np.ones((1, 1))}}, "score has the wrong shape"),
        ({"dates": np.array(["2024-01-02", "2024-01-01"], "datetime64[D]")}, "ascending"),
    ],
)
def test_invalid_markets(changes: dict[str, object], message: str) -> None:
    market = make_market(close=[[1, 2], [3, 4]])
    with pytest.raises(EngineError, match=message):
        replace(market, **changes)  # type: ignore[arg-type]
