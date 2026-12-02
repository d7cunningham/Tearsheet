"""Daily prices from Yahoo Finance, through the unofficial `yfinance` package."""

import pandas as pd
import yfinance as yf

from tearsheet.data.errors import ProviderError
from tearsheet.data.prices import unadjust_splits


class YahooPrices:
    """Price provider backed by Yahoo Finance."""

    def fetch(self, ticker: str) -> pd.DataFrame:
        """Return the full daily history, as traded."""
        try:
            raw = yf.Ticker(ticker).history(period="max", auto_adjust=False, actions=True)
        except Exception as error:  # yfinance raises many undocumented types.
            raise ProviderError(f"{ticker}: Yahoo request failed ({error})") from error
        if raw.empty:
            raise ProviderError(f"{ticker}: Yahoo has no prices for this ticker")
        return from_yahoo(raw)


def from_yahoo(raw: pd.DataFrame) -> pd.DataFrame:
    """Convert a Yahoo history to the canonical as-traded format.

    Yahoo's prices are split-adjusted even with `auto_adjust=False`; that flag only controls
    the dividend adjustment.
    """
    dividend = raw["Dividends"].fillna(0.0)
    if "Capital Gains" in raw:  # Funds report these distributions separately.
        dividend = dividend + raw["Capital Gains"].fillna(0.0)
    index = pd.DatetimeIndex(raw.index)
    frame = pd.DataFrame(
        {
            "date": index.tz_localize(None).normalize(),
            "open": raw["Open"].to_numpy(),
            "high": raw["High"].to_numpy(),
            "low": raw["Low"].to_numpy(),
            "close": raw["Close"].to_numpy(),
            "volume": raw["Volume"].to_numpy(),
            "dividend": dividend.to_numpy(),
            "split": raw["Stock Splits"].fillna(0.0).replace(0.0, 1.0).to_numpy(),
        }
    )
    return unadjust_splits(frame)
