"""The tone of annual and quarterly reports, from the Loughran-McDonald word lists.

General sentiment lists misread finance: "liability", "tax" and "capital" count as negative in them.
Loughran and McDonald (2011) built lists from words as 10-Ks use them.

Two sources give word counts, and they are never mixed:

- The authors' own counts of every filing since 1993. They include exhibits, and come out once a
  year, so they suit a long backtest.
- Counts made here from the main document of a filing, which are available the same day.

The lists are free for research, but may not be redistributed, so they are downloaded and not part
of this project.
"""

import os
import re
import tempfile
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import httpx2
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.company import Filing
from tearsheet.data.errors import ProviderError
from tearsheet.data.filing_text import read_paragraphs

WORDS = "score/words"
HISTORY = "score/tone_history"

CATEGORIES = ("negative", "positive", "uncertainty", "litigious")
ANNUAL_FORMS = ("10-K", "10-K405", "10-KT")

_PAGES = {
    WORDS: "https://sraf.nd.edu/loughranmcdonald-master-dictionary/",
    HISTORY: "https://sraf.nd.edu/sec-edgar-data/lm_10x_summaries/",
}
_FILES = {WORDS: r"MasterDictionary[^<]*\.csv", HISTORY: r"10X_Summaries[^<]*\.csv"}
_DOWNLOAD = "https://drive.usercontent.google.com/download?id={id}&export=download&confirm=t"

_TOKEN = re.compile(r"[A-Za-z]{2,}")
_NUMERIC = 0.1  # Rows with more digits than this are tables, as in the authors' own method.
_FIRST_YEAR = 2008


@dataclass(frozen=True)
class Tone:
    """How many words of a filing are in each list."""

    words: int
    negative: int
    positive: int
    uncertainty: int
    litigious: int

    def share(self, category: str) -> float:
        """Return the part of all words that is in one list."""
        return float(getattr(self, category) / self.words) if self.words else 0.0


class WordLists:
    """The dictionary, ready for counting."""

    def __init__(self, table: pd.DataFrame) -> None:
        self._known = frozenset(table["word"])
        self._lists = {name: frozenset(table.loc[table[name], "word"]) for name in CATEGORIES}

    def count(self, paragraphs: Iterable[str]) -> Tone:
        """Count the words of a text. Only words in the dictionary count towards the total."""
        tally: Counter[str] = Counter()
        for text in paragraphs:
            if sum(c.isdigit() for c in text) <= _NUMERIC * len(text):
                tally.update(word.upper() for word in _TOKEN.findall(text))
        found = {
            name: sum(n for word, n in tally.items() if word in words)
            for name, words in self._lists.items()
        }
        return Tone(words=sum(n for word, n in tally.items() if word in self._known), **found)


def load_words(cache: Cache) -> WordLists | None:
    """Return the word lists, or None if never downloaded."""
    return WordLists(cache.read_frame(WORDS)) if cache.has_frame(WORDS) else None


def update_words(cache: Cache, transport: httpx2.BaseTransport | None = None) -> None:
    """Download the word lists."""
    # A year in these columns says when the word was added, and a negative one when it was removed.
    flags = ", ".join(f"{name.title()} > 0 AS {name}" for name in CATEGORIES)
    table = _fetch(WORDS, f"SELECT Word AS word, {flags} FROM {{file}}", transport)
    if not len(table) or not table["negative"].any():
        raise ProviderError("The Loughran-McDonald word list has an unexpected format")
    cache.write_frame(WORDS, table)


def update_history(cache: Cache, transport: httpx2.BaseTransport | None = None) -> None:
    """Download the authors' word counts of every annual report."""
    counts = ", ".join(f"N_{name.title()}::INTEGER AS {name}" for name in CATEGORIES)
    forms = ", ".join(f"'{form}'" for form in ANNUAL_FORMS)
    table = _fetch(
        HISTORY,
        f"""
        SELECT CIK::BIGINT AS cik, strptime(FILING_DATE::VARCHAR, '%Y%m%d') AS filed,
               SIC::INTEGER AS sic, N_Words::INTEGER AS words, {counts}
        FROM {{file}}
        WHERE FORM_TYPE IN ({forms}) AND FILING_DATE >= {_FIRST_YEAR}0000 AND N_Words > 0
        ORDER BY cik, filed
        """,
        transport,
    )
    if table.empty:
        raise ProviderError("The Loughran-McDonald filing counts have an unexpected format")
    cache.write_frame(HISTORY, table)


def _fetch(name: str, sql: str, transport: httpx2.BaseTransport | None) -> pd.DataFrame:
    """Find the current file on the authors' page, download it and read a part of it."""
    handle, path = tempfile.mkstemp(suffix=".csv")
    try:
        with (
            os.fdopen(handle, "wb") as file,
            httpx2.Client(timeout=120, transport=transport, follow_redirects=True) as http,
        ):
            page = http.get(_PAGES[name])
            page.raise_for_status()
            link = re.search(
                r'drive\.google\.com/file/d/([\w-]+)[^"]*"[^>]*>(?:\s|<[^>]+>)*[^<]*'
                + _FILES[name],
                page.text,
            )
            if link is None:
                raise ProviderError("The page with the Loughran-McDonald files has changed")
            with http.stream("GET", _DOWNLOAD.format(id=link[1])) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    file.write(chunk)
        source = "read_csv('" + path.replace("'", "''") + "')"
        with duckdb.connect() as connection:
            return connection.execute(sql.format(file=source)).df()
    except (httpx2.HTTPError, duckdb.Error) as error:
        raise ProviderError(f"Couldn't download the Loughran-McDonald data ({error})") from error
    finally:
        Path(path).unlink(missing_ok=True)


# Counts made here


def count_filing(cache: Cache, words: WordLists, filing: Filing, content: bytes | None) -> Tone:
    """Count one filing, or return the earlier count. Filings never change."""
    stored = read_count(cache, filing)
    if stored is not None:
        return stored
    if content is None:
        raise ProviderError(f"{filing.document} hasn't been downloaded")
    tone = words.count(read_paragraphs(content))
    cache.write_count(filing.cik, filing.accession, asdict(tone))
    return tone


def read_count(cache: Cache, filing: Filing) -> Tone | None:
    """Return the stored count of a filing."""
    stored = cache.read_count(filing.cik, filing.accession)
    return Tone(**stored) if stored is not None else None


def annual_reports(filings: Sequence[Filing]) -> list[Filing]:
    """Return annual reports, newest first."""
    return [f for f in filings if f.form == "10-K" and f.document]
