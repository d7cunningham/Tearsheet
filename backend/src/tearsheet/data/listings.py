"""Finding a listed company by its name, its ticker, or something close to either.

The names come from the SEC's list of companies, which has the largest first. That order settles
which of several matches is most likely meant.
"""

import re
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.tickers import normalise_ticker

LISTINGS = "listings"
_MOST_AGE_DAYS = 7
_ALIKE = 0.75
_LEAST_LETTERS = 4  # Shorter words resemble too many others to guess from.
_SWAPPED = 0.95
_SHORT_TICKER = 3  # Something this short is more likely a ticker than the start of a name.

# Names that people use, but that aren't in the registered name.
_KNOWN_AS = {
    "amex": "AXP",
    "aws": "AMZN",
    "bofa": "BAC",
    "coke": "KO",
    "facebook": "META",
    "geico": "BRK-B",
    "google": "GOOGL",
    "instagram": "META",
    "j j": "JNJ",
    "kfc": "YUM",
    "marlboro": "MO",
    "olive garden": "DRI",
    "p g": "PG",
    "raytheon": "RTX",
    "snapchat": "SNAP",
    "square": "XYZ",
    "taco bell": "YUM",
    "tj maxx": "TJX",
    "whatsapp": "META",
    "youtube": "GOOGL",
}
_LEGAL = re.compile(
    r"( (ag|cl|class|co|com|company|companies|corp|corporation|group|holdings?|inc|incorporated"
    r"|limited|llc|lp|ltd|new|nv|plc|sa))+$"
)
_SKIPPED = frozenset(("and", "the"))

_downloading = threading.Lock()


@dataclass(frozen=True)
class Listing:
    """One company. `sure` is False if its name is only similar to what was typed."""

    ticker: str
    name: str
    sure: bool = True


def update_listings(cache: Cache, client: EdgarClient) -> None:
    """Download the names of all listed companies, unless that was done in the past week."""
    with _downloading:  # Every letter typed asks for this.
        if cache.frame_age_days(LISTINGS) > _MOST_AGE_DAYS:
            cache.write_frame(LISTINGS, client.listings())


def find_companies(cache: Cache, text: str, most: int = 8) -> list[Listing]:
    """Return the companies that best fit what was typed, likeliest first."""
    if not cache.has_frame(LISTINGS):
        return []
    return search(cache.read_frame(LISTINGS).sort_values("rank"), text, most)


def resolve_ticker(cache: Cache, text: str) -> str:
    """Return the ticker meant by a ticker or a name.

    A name that is only similar to what was typed is suggested and not used, as a report on the
    wrong company would cost time and money. Tickers that aren't on the list are taken as they are.
    """
    found = find_companies(cache, text, 1)
    if found and found[0].sure:
        return found[0].ticker
    try:
        ticker = normalise_ticker(text)
    except DataError:
        ticker = None
    if found:
        raise DataError(
            f"There is no company called {text.strip()!r}. Did you mean {found[0].name} "
            f"({found[0].ticker})?"
        )
    if ticker is None:
        raise DataError(f"There is no company called {text.strip()!r}")
    return ticker


def search(listings: pd.DataFrame, text: str, most: int) -> list[Listing]:
    """Search a table of `ticker`, `cik` and `name`, with the largest companies first."""
    typed, query = text.strip().replace(".", "-"), _clean(text)
    if not query:
        return []
    rows = list(zip(listings["ticker"], listings["cik"], listings["name"], strict=True))
    names = [_clean(name) for _, _, name in rows]
    tiers = [
        _tier(typed, query, ticker, name) for (ticker, _, _), name in zip(rows, names, strict=True)
    ]
    matches = sorted((tier, i) for i, tier in enumerate(tiers) if tier is not None)
    sure = bool(matches)
    order = [i for _, i in matches]
    if not sure:
        order = _similar(query, [ticker for ticker, _, _ in rows], names)
    found: list[Listing] = []
    seen = set()
    for i in order:
        ticker, cik, name = rows[i]
        if cik in seen:  # Another share class of the same company.
            continue
        seen.add(cik)
        found.append(Listing(ticker, tidy(name), sure))
        if len(found) == most:
            break
    return found


def _tier(typed: str, query: str, ticker: str, name: str) -> int | None:
    """Rank a match from 0, the best, or return None without one."""
    if typed == ticker or _KNOWN_AS.get(query) == ticker:
        return 0
    if len(typed) <= _SHORT_TICKER and typed.upper() == ticker:
        return 0
    joined, squeezed = name.replace(" ", ""), query.replace(" ", "")
    if typed.upper() == ticker or joined == squeezed or f"{name} ".startswith(f"{query} "):
        return 1
    if joined.startswith(squeezed) or ticker.startswith(typed.upper()):
        return 2
    words, wanted = name.split(), query.split()
    if set(wanted) <= set(words):
        return 2
    if all(any(word.startswith(part) for word in words) for part in wanted):
        return 3
    return None


def _similar(query: str, tickers: Sequence[str], names: Sequence[str]) -> list[int]:
    """Find names that differ by a few letters, such as a typing mistake."""
    squeezed = query.replace(" ", "")
    if len(squeezed) < _LEAST_LETTERS:
        return []
    letters = sorted(squeezed)
    matcher = SequenceMatcher(b=squeezed, autojunk=False)

    def likeness(candidates: Iterable[str]) -> float:
        best = 0.0
        for candidate in candidates:
            matcher.set_seq1(candidate)
            if matcher.real_quick_ratio() >= _ALIKE and matcher.quick_ratio() >= _ALIKE:
                best = max(best, matcher.ratio())
            if candidate[:1] == squeezed[0] and sorted(candidate) == letters:
                best = max(best, _SWAPPED)
        return best

    known: dict[str, float] = {}
    for alias, ticker in _KNOWN_AS.items():
        known[ticker] = max(known.get(ticker, 0.0), likeness([alias]))
    found = []
    for i, (ticker, name) in enumerate(zip(tickers, names, strict=True)):
        words = name.split()
        starts = {"".join(words[:count]) for count in (1, 2, len(words))}
        score = max(known.get(ticker, 0.0), likeness(starts))
        if score >= _ALIKE:
            # In steps, so that among equally similar names the largest company comes first.
            found.append((-round(score, 1), i))
    return [i for _, i in sorted(found)]


def _clean(name: str) -> str:
    """Reduce a name to the words that identify a company."""
    name = re.sub(r"/[a-z]+/?$", "", name.strip().lower())
    name = re.sub(r"['\N{RIGHT SINGLE QUOTATION MARK}]", "", name)
    words = [word for word in re.findall(r"\w+", name) if word not in _SKIPPED]
    return _LEGAL.sub("", " ".join(words))


def tidy(name: str) -> str:
    """Write a name in capitals, as many are in the list, the usual way."""
    name = re.sub(r"\s*/[A-Za-z]+/?$", "", name)
    return " ".join(
        word.lower()
        if word in _SMALL
        else word.capitalize()
        if word.isupper()
        and "&" not in word
        and (len(word) > _LONGEST_INITIALS or word.strip(".,") in _SHORT_WORDS)
        else word
        for word in name.split()
    )


_LONGEST_INITIALS = 3
_SMALL = frozenset(("AND", "FOR", "OF", "THE"))
_SHORT_WORDS = frozenset(("AIR", "CO", "COM", "ELI", "GAP", "INC", "LTD", "NEW", "OIL"))
