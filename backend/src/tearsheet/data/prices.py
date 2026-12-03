"""The canonical price format and the interface every price source implements.

Prices are stored **as traded**: what you would have seen on the screen that day, with
dividends and splits recorded alongside. Adjusted prices are derived when needed. An
adjusted history changes every time a company pays a dividend or splits its stock, so it
makes a poor thing to store, and it can't be combined with share counts from old filings.
"""

from datetime import date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from tearsheet.data.errors import ProviderError

PRICE_COLUMNS = ["date", "open", "high", "low", "close", "volume", "dividend", "split"]

NEW_YORK = ZoneInfo("America/New_York")
_BAR_COMPLETE = time(17, 0)


class PriceProvider(Protocol):
    """A source of daily prices."""

    def fetch(self, ticker: str) -> pd.DataFrame:
        """Return the full daily history in canonical form.

        Columns are `PRICE_COLUMNS`. `dividend` is cash per share on the ex-date and `split`
        is new shares per old share on the effective date (1.0 on ordinary days).
        """
        ...


def unadjust_splits(prices: pd.DataFrame) -> pd.DataFrame:
    """Convert split-adjusted prices, dividends and volume to as-traded values.

    A price on day *t* was divided by every split after *t*, so multiply them back. The
    split on day *t* itself is excluded because that day already trades at the new price.
    """
    result = prices.copy()
    split = result["split"].to_numpy(dtype=float)
    through_today = np.cumprod(split[::-1])[::-1]
    later_splits = through_today / split
    for column in ("open", "high", "low", "close", "dividend"):
        result[column] = result[column].to_numpy(dtype=float) * later_splits
    result["volume"] = result["volume"].to_numpy(dtype=float) / later_splits
    return result


def last_complete_day(now: datetime) -> date:
    """Return the latest calendar day whose trading is over."""
    local = now.astimezone(NEW_YORK)
    return local.date() if local.time() >= _BAR_COMPLETE else local.date() - _ONE_DAY


def clean_prices(prices: pd.DataFrame, ticker: str, now: datetime) -> pd.DataFrame:
    """Validate a raw history and drop bars that can't be used.

    The current day's bar is dropped until the market has closed, because its "close" is
    only the latest trade.
    """
    frame = prices[PRICE_COLUMNS].copy()
    frame["date"] = pd.to_datetime(frame["date"]).astype("datetime64[s]")
    frame = frame.sort_values("date", ignore_index=True)
    if frame["date"].duplicated().any():
        raise ProviderError(f"{ticker}: the price source returned duplicate dates")

    frame = frame[frame["date"] <= pd.Timestamp(last_complete_day(now))].reset_index(drop=True)

    frame["dividend"] = frame["dividend"].fillna(0.0)
    frame["split"] = frame["split"].fillna(1.0).replace(0.0, 1.0)
    if (frame["split"] < 0).any() or (frame["dividend"] < 0).any():
        raise ProviderError(f"{ticker}: the price source returned a negative split or dividend")

    for column in ("open", "high", "low", "close"):
        frame[column] = frame[column].where(frame[column] > 0)
    frame = _drop_unpriced_bars(frame)
    if frame.empty:
        raise ProviderError(f"{ticker}: the price source returned no usable prices")
    return frame


def _drop_unpriced_bars(frame: pd.DataFrame) -> pd.DataFrame:
    """Drop bars without a close, moving their dividends and splits to the next real bar."""
    priced = frame["close"].notna()
    if priced.all():
        return frame
    group = priced[::-1].cumsum()[::-1]  # Each unpriced bar joins the priced bar after it.
    result = frame[priced].copy()
    result["dividend"] = frame.groupby(group)["dividend"].sum().loc[group[priced]].to_numpy()
    result["split"] = frame.groupby(group)["split"].prod().loc[group[priced]].to_numpy()
    return result.reset_index(drop=True)


_ONE_DAY = timedelta(days=1)
