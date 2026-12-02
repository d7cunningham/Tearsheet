"""Price cleaning, adjustment and caching."""

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError, NotCachedError, ProviderError
from tearsheet.data.prices import clean_prices
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.yahoo import from_yahoo

LATER = datetime(2030, 1, 1, tzinfo=UTC)


def price_frame(closes: list[float], start: str = "2024-01-01") -> pd.DataFrame:
    frame = pd.DataFrame({"date": pd.bdate_range(start, periods=len(closes)), "close": closes})
    for column in ("open", "high", "low"):
        frame[column] = frame["close"]
    return frame.assign(volume=100.0, dividend=0.0, split=1.0)


def test_yahoo_prices_are_converted_to_as_traded() -> None:
    """Apple around its 7-for-1 split on 2014-06-09, using Yahoo's figures.

    Yahoo also divides by the 4-for-1 split of August 2020. Apple really closed at $645.57 on
    6 June 2014 and $93.70 on 9 June.
    """
    index = pd.DatetimeIndex(["2014-05-08", "2014-06-06", "2014-06-09", "2020-08-31"])
    close = [20.999643, 23.056070, 23.424999, 129.039993]
    raw = pd.DataFrame(
        {
            "Open": close, "High": close, "Low": close, "Close": close,
            "Volume": [2800.0] * 4,
            "Dividends": [0.1175, 0, 0, 0],
            "Stock Splits": [0, 0, 7.0, 4.0],
        },
        index=index.tz_localize("America/New_York"),
    )  # fmt: skip
    prices = from_yahoo(raw)
    assert prices["close"].round(2).tolist() == [587.99, 645.57, 93.70, 129.04]
    assert prices["volume"].tolist() == [100, 100, 700, 2800]
    assert prices["dividend"].iloc[0] == pytest.approx(3.29)  # Apple declared $3.29.


def test_fund_capital_gains_count_as_dividends() -> None:
    raw = pd.DataFrame(
        {
            "Open": [10.0], "High": [10.0], "Low": [10.0], "Close": [10.0], "Volume": [1],
            "Dividends": [0.1], "Stock Splits": [0.0], "Capital Gains": [0.4],
        },
        index=pd.DatetimeIndex(["2024-01-02"], tz="America/New_York"),
    )  # fmt: skip
    assert from_yahoo(raw)["dividend"].tolist() == pytest.approx([0.5])


@pytest.mark.parametrize(("hour_utc", "bars"), [(18, 4), (23, 5)])
def test_todays_bar_is_dropped_until_the_market_closes(hour_utc: int, bars: int) -> None:
    # The fifth bar is Friday 2024-01-05. New York is five hours behind UTC.
    now = datetime(2024, 1, 5, hour_utc, tzinfo=UTC)
    assert len(clean_prices(price_frame([1, 2, 3, 4, 5]), "A", now)) == bars


def test_actions_on_unpriced_days_move_to_the_next_bar() -> None:
    frame = price_frame([10, np.nan, 5, 5])
    frame.loc[1, ["split", "dividend"]] = [2.0, 0.5]
    cleaned = clean_prices(frame, "A", LATER)
    assert cleaned["close"].tolist() == [10, 5, 5]
    assert cleaned["split"].tolist() == [1, 2, 1]
    assert cleaned["dividend"].tolist() == [0, 0.5, 0]


def test_zero_prices_count_as_missing() -> None:
    frame = price_frame([10, 11])
    frame.loc[0, "open"] = 0.0
    assert np.isnan(clean_prices(frame, "A", LATER)["open"].iloc[0])


def test_duplicate_dates_are_rejected() -> None:
    frame = pd.concat([price_frame([10]), price_frame([11])])
    with pytest.raises(ProviderError, match="duplicate"):
        clean_prices(frame, "A", LATER)


def test_cache_round_trip(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    prices = clean_prices(price_frame([10, 11, 12]), "A", LATER)
    cache.write_prices("A", prices)
    cache.write_prices("B", prices)

    stored = cache.read_prices(["B", "A"])
    assert stored["ticker"].tolist() == ["B"] * 3 + ["A"] * 3
    assert stored["close"].tolist() == [10, 11, 12] * 2
    assert cache.price_summary()["bars"].tolist() == [3, 3]
    assert not list(tmp_path.rglob("*.tmp"))


def test_cache_refuses_a_truncated_history(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    full = clean_prices(price_frame([10, 11, 12, 13]), "A", LATER)
    cache.write_prices("A", full)
    with pytest.raises(DataError, match="Kept the cached version"):
        cache.write_prices("A", full.iloc[2:])
    assert len(cache.read_prices(["A"])) == 4


def test_missing_prices_explain_what_to_run(tmp_path: Path) -> None:
    with pytest.raises(NotCachedError, match="tearsheet data update SPY"):
        Cache(tmp_path).read_prices(["SPY"])


def test_tickers() -> None:
    assert normalise_ticker(" brk.b ") == "BRK-B"
    assert normalise_ticker("^GSPC") == "^GSPC"
    for bad in ("", "../secrets", "A/B", "A B", "TOOLONGTICKER"):
        with pytest.raises(DataError):
            normalise_ticker(bad)
