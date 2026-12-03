"""A small made-up index for testing the score, with thirty companies in two sectors."""

import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.data.attention import VIEWS
from tearsheet.data.cache import Cache
from tearsheet.data.company import INDUSTRIES
from tearsheet.data.edgar import FACT_COLUMNS
from tearsheet.data.membership import MEMBERS
from tearsheet.data.tone import HISTORY
from tests.test_prices import price_frame

COUNT = 30
TICKERS = [f"T{i}" for i in range(COUNT)]
SHOP, COMPUTERS = 5311, 3571
FIRST_YEAR = 2008


def number(ticker: str) -> int:
    return TICKERS.index(ticker) + 1


def quality(ticker: str) -> float:
    """How good a company is, from 0 to 1. The ranking is mixed across sectors."""
    return ((number(ticker) * 7) % COUNT) / (COUNT - 1)


def industry(ticker: str) -> int:
    return SHOP if number(ticker) % 2 else COMPUTERS


def prices(ticker: str, end: str, drift: float = 0.0) -> pd.DataFrame:
    """Prices since 2010 that rise faster for good companies if `drift` is positive."""
    days = pd.bdate_range("2010-01-01", end)
    rng = np.random.default_rng(zlib.crc32(ticker.encode()))
    daily = rng.normal(0.0003 + drift * (quality(ticker) - 0.5), 0.01, len(days))
    return price_frame((50 * np.exp(daily.cumsum())).tolist(), "2010-01-01")


def facts(ticker: str, until: int) -> pd.DataFrame:
    """Annual reports, filed every February. Good companies earn more on the same assets."""
    good = quality(ticker)
    rows: list[tuple[Any, ...]] = []
    for year in range(FIRST_YEAR, until):
        size = 1e9 * (1.02 + 0.1 * good) ** (year - FIRST_YEAR)
        flows = {
            "Revenues": size,
            "GrossProfit": size * (0.2 + 0.3 * good),
            "OperatingIncomeLoss": size * (0.05 + 0.2 * good),
            "NetIncomeLoss": size * (0.03 + 0.15 * good),
            "NetCashProvidedByUsedInOperatingActivities": size * (0.03 + 0.2 * good),
            "InterestExpense": size * 0.01,
            "DepreciationDepletionAndAmortization": size * 0.03,
        }
        stocks = {
            "Assets": size,
            "StockholdersEquity": size * 0.5,
            "LongTermDebtNoncurrent": size * (0.4 - 0.3 * good),
        }
        filed = f"{year + 1}-02-01"
        for tag, value in flows.items():
            rows.append(
                ("us-gaap", tag, "USD", f"{year}-01-01", f"{year}-12-31", value, "a", "10-K", filed)
            )
        for tag, value in stocks.items():
            rows.append(("us-gaap", tag, "USD", None, f"{year}-12-31", value, "a", "10-K", filed))
        rows.append(
            ("dei", "EntityCommonStockSharesOutstanding", "shares", None, filed, 2e7, "a", "10-K",
             filed)
        )  # fmt: skip
    table = pd.DataFrame(rows, columns=FACT_COLUMNS)
    for column in ("start", "end", "filed"):
        table[column] = pd.to_datetime(table[column])
    return table


def write_universe(root: Path, end: str = "2016-06-30", drift: float = 0.0) -> Cache:
    """Store everything the score needs, as if it had been downloaded on `end`."""
    cache = Cache(root)
    last = pd.Timestamp(end)
    cache.write_companies({ticker: number(ticker) for ticker in TICKERS})
    cache.write_prices("SPY", price_frame([100.0] * len(pd.bdate_range("2010-01-01", end)),
                                          "2010-01-01"))  # fmt: skip
    history, views = [], []
    for ticker in TICKERS:
        cache.write_prices(ticker, prices(ticker, end, drift))
        table = facts(ticker, last.year + 1)
        cache.write_facts(number(ticker), table[table["filed"] <= last])
        for year in range(2009, last.year + 1):
            filed = pd.Timestamp(f"{year}-02-01")
            negative = int(300 - 200 * quality(ticker) + (year * number(ticker)) % 17)
            history.append((number(ticker), filed, industry(ticker), 10_000, negative, 50, 100, 80))
        if industry(ticker) == SHOP:
            months = pd.date_range("2012-01-01", last, freq="MS")
            growth = (1 + 0.02 * quality(ticker)) ** np.arange(len(months))
            views.append(
                pd.DataFrame({"ticker": ticker, "article": ticker, "month": months,
                              "views": 5000 * growth})
            )  # fmt: skip
    columns = ["cik", "filed", "sic", "words", "negative", "positive", "uncertainty", "litigious"]
    tone = pd.DataFrame(history, columns=columns)
    cache.write_frame(HISTORY, tone[tone["filed"] <= last])
    cache.write_frame(VIEWS, pd.concat(views))
    cache.write_frame(
        INDUSTRIES,
        pd.DataFrame(
            [(number(t), t, f"{t} Inc", industry(t), 1e9, 1e9) for t in TICKERS],
            columns=["cik", "ticker", "name", "sic", "revenue", "assets"],
        ),
    )
    members = pd.DataFrame(
        {
            "ticker": [*TICKERS, "LOST"],
            "cik": [*(number(t) for t in TICKERS), 0],
            "name": [*(f"{t} Inc" for t in TICKERS), "Lost Inc"],
            "article": [*TICKERS, ""],
            "start": pd.Timestamp("1990-01-01"),
            "end": [*([pd.NaT] * COUNT), pd.Timestamp("2014-01-01")],
        }
    )
    cache.write_frame(MEMBERS, members)
    return cache
