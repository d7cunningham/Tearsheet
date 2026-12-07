"""Finding companies by name, ticker or something similar."""

from pathlib import Path

import httpx2
import pandas as pd
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.listings import (
    LISTINGS,
    find_companies,
    resolve_ticker,
    tidy,
    update_listings,
)

# The largest company first, like the SEC's own list.
ROWS = [
    ("AAPL", 1, "Apple Inc."),
    ("GOOGL", 2, "Alphabet Inc."),
    ("MSFT", 3, "MICROSOFT CORP"),
    ("TSLA", 4, "Tesla, Inc."),
    ("BRK-B", 5, "BERKSHIRE HATHAWAY INC"),
    ("JPM", 6, "JPMORGAN CHASE & CO"),
    ("MU", 7, "MICRON TECHNOLOGY INC"),
    ("BAC", 8, "BANK OF AMERICA CORP /DE/"),
    ("PG", 9, "PROCTER & GAMBLE Co"),
    ("MCD", 10, "MCDONALDS CORP"),
    ("DIS", 11, "Walt Disney Co"),
    ("TMUS", 12, "T-Mobile US, Inc."),
    ("T", 13, "AT&T INC."),
    ("F", 14, "FORD MOTOR CO"),
    ("APLE", 15, "Apple Hospitality REIT, Inc."),
    ("TELA", 16, "TELA Bio, Inc."),
    ("GOOG", 2, "Alphabet Inc."),
    ("FORD", 17, "FORWARD INDUSTRIES, INC."),
]


@pytest.fixture
def cache(tmp_path: Path) -> Cache:
    cache = Cache(tmp_path)
    frame = pd.DataFrame(ROWS, columns=["ticker", "cik", "name"])
    cache.write_frame(LISTINGS, frame.assign(rank=range(len(frame))))
    return cache


@pytest.mark.parametrize(
    ("typed", "ticker"),
    [
        ("AAPL", "AAPL"),
        ("aapl", "AAPL"),
        ("apple", "AAPL"),  # The larger of two.
        ("Apple Hospitality", "APLE"),
        ("  microsoft corporation ", "MSFT"),
        ("micro", "MSFT"),
        ("brk.b", "BRK-B"),
        ("jp morgan", "JPM"),
        ("bank of america", "BAC"),
        ("procter and gamble", "PG"),
        ("P&G", "PG"),
        ("McDonald's", "MCD"),
        ("disney", "DIS"),
        ("at&t", "T"),
        ("t", "T"),  # And not T-Mobile, which is larger.
        ("google", "GOOGL"),
        ("GOOG", "GOOG"),
        ("ford", "F"),
        ("FORD", "FORD"),  # In capitals it means the ticker.
    ],
)
def test_names_and_tickers(cache: Cache, typed: str, ticker: str) -> None:
    assert resolve_ticker(cache, typed) == ticker


@pytest.mark.parametrize(
    ("typed", "ticker"),
    [("mircosoft", "MSFT"), ("telsa", "TSLA"), ("gogle", "GOOGL"), ("berkshire hathway", "BRK-B")],
)
def test_typing_mistakes_are_suggested_but_not_acted_on(
    cache: Cache, typed: str, ticker: str
) -> None:
    best = find_companies(cache, typed)[0]
    assert (best.ticker, best.sure) == (ticker, False)
    with pytest.raises(DataError, match=rf"Did you mean .* \({ticker}\)"):
        resolve_ticker(cache, typed)


def test_a_company_appears_once(cache: Cache) -> None:
    assert [found.ticker for found in find_companies(cache, "alphabet")] == ["GOOGL"]
    assert len(find_companies(cache, "a", most=3)) == 3


@pytest.mark.parametrize("typed", ["", "  ", "&", "zzzzzz", "../x"])
def test_nothing_found(cache: Cache, typed: str) -> None:
    assert find_companies(cache, typed) == []


def test_tickers_that_are_not_listed_are_passed_on(cache: Cache, tmp_path: Path) -> None:
    assert resolve_ticker(cache, "QQQ") == "QQQ"
    assert resolve_ticker(Cache(tmp_path / "empty"), "aapl") == "AAPL"
    with pytest.raises(DataError, match="no company called"):
        resolve_ticker(cache, "no such company")


def test_names_in_capitals() -> None:
    assert tidy("BANK OF AMERICA CORP /DE/") == "Bank of America Corp"
    assert tidy("RTX Corp") == "RTX Corp"


def test_the_list_is_downloaded_once(tmp_path: Path) -> None:
    calls = []

    def sec(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.path)
        rows = [{"ticker": t.replace("-", "."), "cik_str": c, "title": n} for t, c, n in ROWS]
        return httpx2.Response(200, json=dict(enumerate(rows)))

    cache, client = Cache(tmp_path), EdgarClient("Test", httpx2.MockTransport(sec))
    for _ in range(2):
        update_listings(cache, client)
    assert len(calls) == 1
    assert resolve_ticker(cache, "berkshire") == "BRK-B"
