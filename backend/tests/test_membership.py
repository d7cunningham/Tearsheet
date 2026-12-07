"""The members of the S&P 500, from Wikipedia."""

import json
from datetime import date
from pathlib import Path

import httpx2
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.errors import ProviderError
from tearsheet.data.membership import (
    members_on,
    memberships,
    parse_changes,
    parse_current,
    update_members,
)
from tearsheet.data.wikimedia import WikimediaClient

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
