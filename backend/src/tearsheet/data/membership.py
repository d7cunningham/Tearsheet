"""Which companies were in the S&P 500 on any date, from Wikipedia's lists.

Testing a rule on today's members would be testing it on companies already known to have done well.
"""

import re
from datetime import date, datetime

import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError, ProviderError
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.wikimedia import WikimediaClient

MEMBERS = "score/members"

_CURRENT_PAGE = "List of S&P 500 companies"
_HISTORY_PAGE = "Historical components of the S&P 500"
_PLAUSIBLE = range(480, 520)

_NOISE = re.compile(r"<ref[^>/]*/>|<ref.*?</ref>|<!--.*?-->", re.DOTALL)
_LINK = re.compile(r"\[\[([^\]|#]+)[^\]|]*(?:\|([^\]]*))?\]\]")


def update_members(cache: Cache, client: WikimediaClient) -> None:
    """Download the index's members, past and present."""
    table = memberships(
        parse_current(client.wikitext(_CURRENT_PAGE)), parse_changes(client.wikitext(_HISTORY_PAGE))
    )
    if int(table["end"].isna().sum()) not in _PLAUSIBLE:
        raise ProviderError("Wikipedia's list of S&P 500 companies couldn't be read")
    cache.write_frame(MEMBERS, table)


def parse_current(wikitext: str) -> pd.DataFrame:
    """Read the table of current members."""
    rows = []
    for cells in _table(wikitext, "constituents"):
        symbol = re.search(r"\|\s*([A-Z][A-Z.-]*)\s*[|}]", cells[0]) if cells else None
        if symbol is None or len(cells) < 7:
            continue
        number = re.search(r"\d+", cells[6])
        added = re.search(r"\d{4}-\d\d-\d\d", cells[5])
        article, name = _link(cells[1])
        rows.append(
            {
                "ticker": normalise_ticker(symbol[1]),
                "cik": int(number[0]) if number else 0,
                "name": name,
                "article": article,
                "added": date.fromisoformat(added[0]) if added else date.min,
            }
        )
    return pd.DataFrame(rows, columns=["ticker", "cik", "name", "article", "added"])


def parse_changes(wikitext: str) -> pd.DataFrame:
    """Read the table of additions and removals as one row per company and day."""
    rows = []
    for cells in _table(wikitext, "changes"):
        day = _day(cells[0]) if cells else None
        if day is None:
            continue
        cells = [*cells, "", "", "", ""]
        for kind, ticker, security in (("add", *cells[1:3]), ("remove", *cells[3:5])):
            try:
                symbol = normalise_ticker(ticker.strip(" |"))
            except DataError:
                continue  # One side of a change is often empty.
            article, name = _link(security)
            rows.append(
                {"day": day, "kind": kind, "ticker": symbol, "name": name, "article": article}
            )
    return pd.DataFrame(rows, columns=["day", "kind", "ticker", "name", "article"])


def memberships(current: pd.DataFrame, changes: pd.DataFrame) -> pd.DataFrame:
    """Return every stay in the index, with an empty `end` for those still in it.

    Companies sometimes change their ticker while they are members. The table of changes then still
    has the old one, so an addition only counts together with a later removal of the same ticker.
    """
    changes = changes.sort_values("day", kind="stable")
    additions = changes[changes["kind"] == "add"]
    stays: list[dict[str, object]] = []
    left: dict[str, date] = {}
    for row in changes[changes["kind"] == "remove"].to_dict("records"):
        ticker, end = str(row["ticker"]), row["day"]
        earlier = left.get(ticker, date.min)
        joined = additions[
            (additions["ticker"] == ticker)
            & (additions["day"] >= earlier)
            & (additions["day"] < end)
        ]["day"]
        left[ticker] = end
        stays.append(
            {
                "ticker": ticker,
                "cik": 0,
                "name": row["name"],
                "article": row["article"],
                "start": joined.iloc[-1] if len(joined) else date.min,
                "end": end,
            }
        )
    for row in current.to_dict("records"):
        start, gone = row.pop("added"), left.get(str(row["ticker"]), date.min)
        if start < gone:  # The list gives the first time it joined, but it has left since.
            again = additions[(additions["ticker"] == row["ticker"]) & (additions["day"] >= gone)]
            start = again["day"].iloc[-1] if len(again) else gone
        stays.append(
            {str(key): value for key, value in row.items()} | {"start": start, "end": None}
        )
    table = pd.DataFrame(stays, columns=["ticker", "cik", "name", "article", "start", "end"])
    for column in ("start", "end"):
        # Dates before the stored range would overflow.
        days = [None if d is None else str(max(d, date(1900, 1, 1))) for d in table[column]]
        table[column] = pd.Series(pd.to_datetime(pd.Series(days, dtype="str"))).astype(
            "datetime64[s]"
        )
    return table


def members_on(members: pd.DataFrame, day: date) -> pd.DataFrame:
    """Return the companies that were in the index on a day."""
    when = pd.Timestamp(day)
    return members[(members["start"] <= when) & ~(members["end"] <= when)]


def _table(wikitext: str, name: str) -> list[list[str]]:
    """Split a table into rows of cells."""
    start = wikitext.find(f'id="{name}"')
    if start < 0:
        raise ProviderError(f"Wikipedia's S&P 500 page has no table {name!r} any more")
    text = _NOISE.sub("", wikitext[start:])
    text = text.split("\n|}")[0]
    rows = re.split(r"\n\|-[^\n]*", text)[1:]
    return [[cell.strip() for cell in re.split(r"\n\|\|?|\|\|", row)[1:]] for row in rows]


def _link(cell: str) -> tuple[str, str]:
    """Return the article a cell links to, and the text it shows."""
    found = _LINK.search(cell)
    if found is None:
        return "", re.sub(r"[\[\]{}|]", "", cell).strip()
    article = found[1].strip()
    return article, (found[2] or article).strip()


def _day(text: str) -> date | None:
    found = re.search(r"([A-Z][a-z]+) (\d{1,2}), (\d{4})", text)
    if found is None:
        return None
    try:
        return datetime.strptime(found[0], "%B %d, %Y").date()  # noqa: DTZ007
    except ValueError:
        return None
