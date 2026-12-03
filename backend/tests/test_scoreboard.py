"""Updating everyone's score."""

from datetime import UTC, date, datetime
from pathlib import Path

import httpx2
import pandas as pd
import pytest

from tearsheet import scoreboard
from tearsheet.backtests import Workspace
from tearsheet.data.errors import DataError, ProviderError
from tearsheet.data.tone import WORDS
from tearsheet.data.update import Update
from tearsheet.data.wikimedia import WikimediaClient
from tearsheet.scoreboard import Scoreboard, ScoreSources
from tests.test_edgar import client as edgar
from tests.test_sentiment import word_table
from tests.universe import COUNT, TICKERS, quality, write_universe

NOW = datetime(2016, 7, 1, 12, tzinfo=UTC)


class NoPrices:
    """Only the company that was taken over should be asked for, as the rest are up to date."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def fetch(self, ticker: str) -> pd.DataFrame:
        self.asked.append(ticker)
        raise ProviderError(f"{ticker}: not found")


def sec(request: httpx2.Request) -> httpx2.Response:
    url = str(request.url)
    if "submissions" in url:
        if "CIK0000000003" in url:
            return httpx2.Response(500)
        table = {
            "accessionNumber": ["a-2", "a-1"],
            "form": ["10-K", "10-K"],
            "filingDate": ["2016-02-01", "2015-02-01"],
            "reportDate": ["2015-12-31", "2014-12-31"],
            "items": ["", ""],
            "primaryDocument": ["new.htm", "old.htm"],
        }
        return httpx2.Response(
            200, json={"name": "X", "sic": "3571", "filings": {"recent": table, "files": []}}
        )
    return httpx2.Response(200, content=b"<p>Sales may mean a loss</p>")


@pytest.fixture
def space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    monkeypatch.setattr(scoreboard, "_LEAST_SCORED", 20)
    monkeypatch.setattr("tearsheet.data.edgar._MIN_INTERVAL", 0.0)
    monkeypatch.setattr(
        scoreboard, "update_factors", lambda _: Update("-", "factors", False, "offline")
    )
    write_universe(tmp_path).write_frame(WORDS, word_table())
    return Workspace(tmp_path, date(2016, 1, 1))


def sources(prices: NoPrices | None = None) -> ScoreSources:
    nothing = WikimediaClient(httpx2.MockTransport(lambda _: httpx2.Response(500)), backoff=0)
    return ScoreSources(prices or NoPrices(), edgar(sec), nothing)


def test_update_scores_every_member(space: Workspace) -> None:
    prices = NoPrices()
    board = Scoreboard(space)
    assert board.update(sources(prices), NOW) == {"scored": COUNT}
    assert prices.asked == ["LOST"]
    found = board.overview()["board"]
    assert found is not None
    assert (found["as_of"], found["members"]) == ("2016-07-01", COUNT)
    totals = [row["score"] for row in found["companies"]]
    assert totals == sorted(totals, reverse=True)
    by_ticker = {row["ticker"]: row["score"] for row in found["companies"]}
    ranked = sorted(TICKERS, key=quality)
    assert sum(by_ticker[t] for t in ranked[-5:]) > sum(by_ticker[t] for t in ranked[:5])
    # One company's failure is reported, and the rest carry on.
    assert "The latest annual report couldn't be read for T2." in found["problems"]
    assert "Factor returns couldn't be updated." in found["problems"]

    again = NoPrices()
    board.update(sources(again), NOW)
    assert again.asked == []  # It isn't asked for again for a while.


def test_too_few_companies_are_not_scored(
    space: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scoreboard, "_LEAST_SCORED", 100)
    with pytest.raises(DataError, match="too few"):
        Scoreboard(space).update(sources(), NOW)
    assert Scoreboard(space).overview()["board"] is None
