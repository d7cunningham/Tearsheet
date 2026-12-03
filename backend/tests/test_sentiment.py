"""Filing tone, consumer attention and the members of the index."""

import json
from datetime import date
from pathlib import Path

import httpx2
import pandas as pd
import pytest

from tearsheet.data.attention import attention_change
from tearsheet.data.cache import Cache
from tearsheet.data.company import Filing
from tearsheet.data.errors import ProviderError
from tearsheet.data.membership import (
    members_on,
    memberships,
    parse_changes,
    parse_current,
    update_members,
)
from tearsheet.data.tone import (
    HISTORY,
    WORDS,
    Tone,
    WordLists,
    count_filing,
    load_words,
    update_history,
    update_words,
)
from tearsheet.data.wikimedia import WikimediaClient
from tearsheet.research.measures import tone_measures, tone_on

# Filing tone


def word_table() -> pd.DataFrame:
    rows = [
        ("LOSS", True, False, False, False),
        ("GAIN", False, True, False, False),
        ("MAY", False, False, True, False),
        ("COURT", False, False, False, True),
        ("WORD", False, False, False, False),
        ("SALES", False, False, False, False),
    ]
    return pd.DataFrame(rows, columns=["word", "negative", "positive", "uncertainty", "litigious"])


def test_words_are_counted_without_tables_and_unknown_words() -> None:
    text = ["Sales may fall: a loss, a LOSS and one gain.", "Loss 1,234 5,678 9,012 (345)"]
    assert WordLists(word_table()).count(text) == Tone(
        words=5, negative=2, positive=1, uncertainty=1, litigious=0
    )


def test_a_filing_is_only_counted_once(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    words = WordLists(word_table())
    filing = Filing(1, "a-1", "10-K", date(2024, 2, 1), None, "", "x.htm")
    with pytest.raises(ProviderError):
        count_filing(cache, words, filing, None)
    first = count_filing(cache, words, filing, b"<p>Sales and loss</p>")
    assert first.words == 2
    assert count_filing(cache, words, filing, None) == first


def test_the_authors_files_are_found_and_reduced(tmp_path: Path) -> None:
    page = (
        '<a href="https://drive.google.com/file/d/{0}/view?usp=sharing">'
        "<span>Loughran-McDonald_{1}_1993-2025.csv</span></a>"
        '<a href="https://drive.google.com/file/d/other/view">Documentation</a>'
    )
    files = {
        # A negative year means that the word was taken off the list.
        "w1": "Word,Negative,Positive,Uncertainty,Litigious\nLOSS,2009,0,0,0\nOLD,-2020,0,0,0\n",
        "h1": "CIK,FILING_DATE,FORM_TYPE,SIC,N_Words,"
        "N_Negative,N_Positive,N_Uncertainty,N_Litigious\n"
        "7,20240201,10-K,3571,100,3,1,2,1\n7,20240501,10-Q,3571,90,3,1,2,1\n"
        "7,20050201,10-K,3571,80,3,1,2,1\n",
    }

    def serve(request: httpx2.Request) -> httpx2.Response:
        if "sraf" in request.url.host:
            words = "dictionary" in request.url.path
            text = page.format(*(("w1", "MasterDictionary") if words else ("h1", "10X_Summaries")))
            return httpx2.Response(200, text=text)
        return httpx2.Response(200, text=files[request.url.params["id"]])

    cache, transport = Cache(tmp_path), httpx2.MockTransport(serve)
    update_words(cache, transport)
    update_history(cache, transport)
    words = load_words(cache)
    assert words is not None
    assert words.count(["loss old"]) == Tone(2, 1, 0, 0, 0)
    (row,) = cache.read_frame(HISTORY).to_dict("records")
    assert (row["cik"], row["filed"], row["words"]) == (7, pd.Timestamp("2024-02-01"), 100)

    moved = httpx2.MockTransport(lambda _: httpx2.Response(200, text="Nothing here"))
    with pytest.raises(ProviderError, match="has changed"):
        update_words(cache, moved)
    assert cache.has_frame(WORDS)


def reports(*rows: tuple[str, int]) -> pd.DataFrame:
    """Annual reports as (filing date, negative words in a thousand)."""
    table = pd.DataFrame(rows, columns=["filed", "negative"])
    table["filed"] = pd.to_datetime(table["filed"])
    return table.assign(words=1000, positive=0, uncertainty=10, litigious=0)


def test_tone_is_known_the_day_after_filing() -> None:
    history = reports(("2022-02-01", 20), ("2023-02-01", 30), ("2023-04-01", 31))
    assert tone_on(history, date(2022, 2, 1)) == (None, None)
    latest, before = tone_on(history, date(2023, 2, 2))
    assert tone_measures(latest, before) == {
        "negative_words": 0.03,
        "negative_change": pytest.approx(0.5),
        "uncertainty_change": 0.0,
    }
    # The corrected report replaces the first one, and isn't compared with it.
    latest, before = tone_on(history, date(2023, 4, 2))
    assert latest is not None
    assert before is not None
    assert (latest.negative, before.negative) == (31, 20)
    # An old report says nothing about today.
    assert tone_on(history, date(2025, 1, 1)) == (None, None)


# Attention


def test_attention_compares_the_same_months() -> None:
    months = pd.date_range("2023-01-01", "2024-06-01", freq="MS")
    views = pd.Series(2000.0, index=months)
    views["2024-03-01":"2024-05-01"] = 3000.0
    assert attention_change(views, date(2024, 6, 10)) == pytest.approx(0.5)
    # May isn't out yet in the first days of June, so February to April count.
    assert attention_change(views, date(2024, 6, 3)) == pytest.approx(1 / 3)
    assert attention_change(views, date(2023, 12, 10)) is None
    assert attention_change(views / 10, date(2024, 6, 10)) is None


def test_wikimedia_answers() -> None:
    def serve(request: httpx2.Request) -> httpx2.Response:
        assert "@" not in request.headers["User-Agent"]
        url = str(request.url)
        if "/Nothing/" in url:
            return httpx2.Response(404)
        if "metrics/pageviews" in url:
            assert "/AT%26T/" in url
            rows = [("2024040100", 5), ("2024050100", 6), ("2024060100", 1)]
            return httpx2.Response(
                200, json={"items": [{"timestamp": t, "views": v} for t, v in rows]}
            )
        return httpx2.Response(500)

    client = WikimediaClient(httpx2.MockTransport(serve), backoff=0)
    # June isn't over.
    assert client.views("AT&T", date(2024, 6, 20)) == {date(2024, 4, 1): 5, date(2024, 5, 1): 6}
    assert client.views("Nothing", date(2024, 6, 20)) == {}


# Members of the index

CURRENT = """{| class="wikitable" id="constituents"
|-
! Symbol !! Security
|-
|| {{NyseSymbol|BRK.B}}
|| [[Berkshire Hathaway|Berkshire]]
|| Financials || Multi || [[Omaha, Nebraska]] || 2010-02-16 || 0001067983 || 1839
|-
|{{NasdaqSymbol|NEW}}
|[[New Corp]]<ref>A | source</ref>
|Tech
|Software
|Austin
|2005-01-03
|0000000002
|2000
|}"""

CHANGES = """{| class="wikitable" id="changes"
|-
! Effective Date !! Added
|-
|June 1, 2020
|NEW
|[[New Corp]]
|OLD
|[[Old Corp]]
|Market value.
|<ref name="x" />
|-
|| March 2, 2015 || OLD || [[Old Corp]] || NEW || [[New Corp]] || Market value.
|-
|January 5, 2012
|
|
|GONE
|Gone Inc
|Acquired.
|}"""


def test_membership_is_rebuilt_for_past_days() -> None:
    members = memberships(parse_current(CURRENT), parse_changes(CHANGES))

    def on(day: str) -> set[str]:
        return set(members_on(members, date.fromisoformat(day))["ticker"])

    assert on("2011-12-30") == {"BRK-B", "NEW", "GONE"}
    assert on("2012-01-05") == {"BRK-B", "NEW"}
    # NEW was out of the index from 2015 to 2020, though the list gives its first day as 2005.
    assert on("2018-01-02") == {"BRK-B", "OLD"}
    assert on("2024-01-02") == {"BRK-B", "NEW"}
    berkshire = members[members["ticker"] == "BRK-B"].iloc[0]
    assert (berkshire["cik"], berkshire["article"]) == (1067983, "Berkshire Hathaway")


def test_a_changed_wikipedia_page_is_refused(tmp_path: Path) -> None:
    def serve(request: httpx2.Request) -> httpx2.Response:
        text = CURRENT if "List" in request.url.params["page"] else CHANGES
        return httpx2.Response(200, content=json.dumps({"parse": {"wikitext": text}}))

    with pytest.raises(ProviderError, match="couldn't be read"):
        update_members(Cache(tmp_path), WikimediaClient(httpx2.MockTransport(serve), backoff=0))
