"""Downloading into the cache, with fake providers."""

from collections.abc import Mapping, Sequence
from pathlib import Path

import httpx2
import pandas as pd
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import ProviderError
from tearsheet.data.successions import PREDECESSORS
from tearsheet.data.update import update_fundamentals, update_prices
from tearsheet.data.yahoo import YahooPrices
from tests.test_prices import price_frame


class FakePrices:
    """Serves A and B, and fails for anything else."""

    def fetch(self, ticker: str) -> pd.DataFrame:
        if ticker not in ("A", "B"):
            raise ProviderError(f"{ticker}: not found")
        return price_frame([10, 11, 12])


def test_one_failure_does_not_stop_the_rest(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    results = update_prices(cache, FakePrices(), ["a", "NOPE", "../x", "B"])
    assert [r.ok for r in results] == [True, False, False, True]
    assert "3 days, 2024-01-01 to 2024-01-03" in results[0].message
    assert cache.has_prices("A")
    assert cache.has_prices("B")
    assert not cache.has_prices("NOPE")


def test_updating_twice_gives_the_same_data(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    update_prices(cache, FakePrices(), ["A"])
    first = cache.read_prices(["A"])
    update_prices(cache, FakePrices(), ["A"])
    pd.testing.assert_frame_equal(first, cache.read_prices(["A"]))


def test_longer_history_replaces_shorter(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    cache.write_prices("A", price_frame([10, 11]))
    update_prices(cache, FakePrices(), ["A"])
    assert len(cache.read_prices(["A"])) == 3


def sec(request: httpx2.Request) -> httpx2.Response:
    """Fake SEC: company 1 has financials, 2 has none and 3 is broken."""
    url = str(request.url)
    if url.endswith("company_tickers.json"):
        rows = [("A", 1), ("ETF", 2), ("BAD", 3)]
        return httpx2.Response(
            200, json={str(i): {"ticker": t, "cik_str": c} for i, (t, c) in enumerate(rows)}
        )
    if "CIK0000000001" in url:
        fact = {"end": "2023-12-31", "val": 5, "accn": "x", "form": "10-K", "filed": "2024-02-01"}
        return httpx2.Response(
            200, json={"facts": {"us-gaap": {"Assets": {"units": {"USD": [fact]}}}}}
        )
    return httpx2.Response(404 if "CIK0000000002" in url else 500)


def test_fundamentals_outcomes(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    client = EdgarClient("Test", httpx2.MockTransport(sec), backoff=0)
    cache.write_without_financials({"A"})
    results = {
        r.ticker: r for r in update_fundamentals(cache, client, ["A", "ETF", "BAD", "UNLISTED"])
    }
    assert results["A"].ok
    assert cache.read_facts(1, ["Assets"])["value"].tolist() == [5]
    # Having no financials is normal for a fund. A server error is not.
    assert results["ETF"].ok
    assert results["UNLISTED"].ok
    assert not results["BAD"].ok
    # Backtests then treat the funds as having no financials, instead of as not downloaded.
    assert cache.read_without_financials() == {"ETF", "UNLISTED"}


def test_companies_that_leave_the_sec_list_are_remembered(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    cache.write_companies({"GONE": 99})
    update_fundamentals(cache, EdgarClient("Test", httpx2.MockTransport(sec)), [])
    assert cache.read_companies() == {"GONE": 99, "A": 1, "ETF": 2, "BAD": 3}


def test_interrupted_write_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = Cache(tmp_path)
    cache.write_prices("A", price_frame([10, 11]))

    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("tearsheet.data.cache.os.replace", fail)
    with pytest.raises(OSError, match="disk full"):
        cache.write_prices("A", price_frame([10, 11, 12]))
    assert len(cache.read_prices(["A"])) == 2
    assert not list(tmp_path.rglob("*.tmp"))


class FakeTicker:
    """Stands in for yfinance.Ticker."""

    def __init__(self, ticker: str) -> None:
        self.ticker = ticker

    def history(self, **_: object) -> pd.DataFrame:
        if self.ticker == "EMPTY":
            return pd.DataFrame()
        raise RuntimeError("rate limited")


@pytest.mark.parametrize(("ticker", "message"), [("EMPTY", "no prices"), ("BUSY", "rate limited")])
def test_yahoo_failures(monkeypatch: pytest.MonkeyPatch, ticker: str, message: str) -> None:
    monkeypatch.setattr("tearsheet.data.yahoo.yf.Ticker", FakeTicker)
    with pytest.raises(ProviderError, match=message):
        YahooPrices().fetch(ticker)


def company_server(entities: Mapping[int, Sequence[tuple[float, str]]]) -> httpx2.MockTransport:
    """Fake SEC where ticker CO is company 10. Values are (total assets, filing date)."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("company_tickers.json"):
            return httpx2.Response(200, json={"0": {"ticker": "CO", "cik_str": 10}})
        facts = [
            {"end": filed, "val": value, "accn": "x", "form": "10-K", "filed": filed}
            for value, filed in entities[int(request.url.path[-15:-5])]
        ]
        return httpx2.Response(
            200, json={"facts": {"us-gaap": {"Assets": {"units": {"USD": facts}}}}}
        )

    return httpx2.MockTransport(handler)


def test_history_follows_a_company_through_reorganisations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(PREDECESSORS, 10, (9, 8))
    entities = {
        10: [(5, "2022-02-01"), (6, "2023-02-01")],
        9: [(3, "2020-02-01"), (4, "2021-02-01"), (99, "2022-03-01")],  # 99: now a subsidiary.
        8: [(1, "2018-02-01"), (2, "2019-02-01"), (98, "2020-02-01")],
    }
    cache = Cache(tmp_path)
    client = EdgarClient("Test", company_server(entities))
    assert all(r.ok for r in update_fundamentals(cache, client, ["CO"]))
    assert cache.read_facts(10, ["Assets"])["value"].tolist() == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize(
    ("listed", "first_filing", "warned"),
    [
        ("2000-01-03", "2026-07-01", True),  # Like Exxon before its history was joined.
        ("2000-01-03", "2009-08-01", False),
        ("2000-01-03", "2011-08-01", False),
        ("2020-01-02", "2020-08-01", False),  # A recent listing.
    ],
)
def test_suspiciously_short_history_is_flagged(
    tmp_path: Path, listed: str, first_filing: str, warned: bool
) -> None:
    cache = Cache(tmp_path)
    cache.write_prices("CO", price_frame([10, 11], start=listed))
    client = EdgarClient("Test", company_server({10: [(1, first_filing)]}))
    (result,) = update_fundamentals(cache, client, ["CO"])
    assert ("WARNING" in result.message) is warned


def test_no_company_is_listed_as_its_own_predecessor() -> None:
    earlier = [number for numbers in PREDECESSORS.values() for number in numbers]
    assert len(earlier) == len(set(earlier))
    assert not set(earlier) & set(PREDECESSORS)
