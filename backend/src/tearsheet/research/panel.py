"""The measures of every S&P 500 member on given days, as they were known then."""

from collections.abc import Callable, Sequence
from datetime import date

import numpy as np
import pandas as pd

from tearsheet.data.attention import VIEWS, attention_change
from tearsheet.data.cache import Cache
from tearsheet.data.company import INDUSTRIES, load_profile
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_fundamentals, load_splits
from tearsheet.data.membership import MEMBERS, members_on
from tearsheet.data.tone import HISTORY, Tone, annual_reports, read_count
from tearsheet.engine.errors import EngineError
from tearsheet.research.industry import FINANCE, is_consumer, sector_of
from tearsheet.research.measures import CompanyMeasures, PriceHistory, tone_measures, tone_on
from tearsheet.research.score import MEASURES

LATEST = "score/latest"

_LEAST_VALUE = 100e6
"""No member of the index is worth less, even in a crisis. If one seems to be, its ticker has passed
to another company or its number of shares is wrong."""

_TONE_COLUMNS = ["filed", *Tone.__dataclass_fields__]

ToneSource = Callable[[int, str], pd.DataFrame]


def build_panel(
    cache: Cache,
    days: Sequence[date],
    tone_of: ToneSource,
    step: Callable[[int, int], None] = lambda done, total: None,
) -> pd.DataFrame:
    """Measure every member on each of `days`.

    Returns a row per day and company. Companies without prices or financials are left out, which
    mostly means those that were later taken over or went bankrupt.
    """
    members = cache.read_frame(MEMBERS)
    present = [(day, members_on(members, day)) for day in days]
    stays: dict[str, list[date]] = {}
    numbers: dict[str, int] = {}
    names: dict[str, str] = {}
    for day, table in present:
        for ticker, cik, name in zip(table["ticker"], table["cik"], table["name"], strict=True):
            stays.setdefault(ticker, []).append(day)
            numbers[ticker] = max(int(cik), numbers.get(ticker, 0))
            names[ticker] = name

    companies, codes = cache.read_companies(), _industry_codes(cache)
    views = _views(cache)
    rows = []
    for number, (ticker, held) in enumerate(stays.items(), 1):
        step(number, len(stays))
        cik = companies.get(ticker) or numbers[ticker]
        if not cache.has_prices(ticker) or not cache.has_facts(cik):
            continue
        sic = codes.get(cik) or _own_code(cache, ticker, cik)
        try:
            measured = CompanyMeasures(
                PriceHistory(cache, ticker),
                load_fundamentals(cache, ticker, cik),
                load_splits(cache, ticker),
            )
        except (DataError, EngineError):
            continue
        sector, reports = sector_of(sic), tone_of(cik, ticker)
        seen = views.get(ticker) if is_consumer(sic) else None
        for day in held:
            found = measured.on(day)
            if found is None or (found.get("market_value") or _LEAST_VALUE) < _LEAST_VALUE:
                continue
            found |= tone_measures(*tone_on(reports, day))
            found["attention_change"] = None if seen is None else attention_change(seen, day)
            rows.append(
                {
                    "day": day,
                    "ticker": ticker,
                    "cik": cik,
                    "name": names[ticker],
                    "sector": sector,
                    "finance": sector == FINANCE,
                    "consumer": is_consumer(sic),
                    **found,
                }
            )
    columns = ["day", "ticker", "cik", "name", "sector", "finance", "consumer"]
    measures = [measure.name for measure in MEASURES]
    panel = pd.DataFrame(rows, columns=[*columns, *measures])
    panel[measures] = panel[measures].astype(float)
    panel["day"] = pd.to_datetime(panel["day"]).astype("datetime64[s]")
    # A company with two share classes is one company.
    return panel.drop_duplicates(["day", "cik"]).reset_index(drop=True)


def published_tone(cache: Cache) -> ToneSource:
    """Read word counts from the Loughran-McDonald file, which goes back furthest."""
    empty = pd.DataFrame(columns=_TONE_COLUMNS)
    if not cache.has_frame(HISTORY):
        return lambda cik, ticker: empty
    groups = {
        int(str(cik)): rows.sort_values("filed").reset_index(drop=True)
        for cik, rows in cache.read_frame(HISTORY).groupby("cik")
    }
    return lambda cik, ticker: groups.get(cik, empty)


def counted_tone(cache: Cache) -> ToneSource:
    """Read word counts made here, which include the latest reports."""

    def read(cik: int, ticker: str) -> pd.DataFrame:
        try:
            filings = annual_reports(load_profile(cache, ticker).filings)
        except DataError:
            filings = []
        rows = [
            {"filed": pd.Timestamp(filing.filed)}
            | {name: getattr(tone, name) for name in Tone.__dataclass_fields__}
            for filing in reversed(filings)
            if (tone := read_count(cache, filing)) is not None
        ]
        return pd.DataFrame(rows, columns=_TONE_COLUMNS)

    return read


def _industry_codes(cache: Cache) -> dict[int, int]:
    """Return every known industry code. The SEC's current ones win."""
    codes: dict[int, int] = {}
    if cache.has_frame(HISTORY):
        past = cache.read_frame(HISTORY)
        past = past[past["sic"] > 0].sort_values("filed").drop_duplicates("cik", keep="last")
        codes |= dict(zip(past["cik"].tolist(), past["sic"].tolist(), strict=True))
    if cache.has_frame(INDUSTRIES):
        now = cache.read_frame(INDUSTRIES)
        codes |= dict(zip(now["cik"].tolist(), now["sic"].tolist(), strict=True))
    return codes


def _own_code(cache: Cache, ticker: str, cik: int) -> int | None:
    """Read a company's industry code from its profile.

    The shared lists lack companies that have just been listed or reorganised.
    """
    if cache.read_companies().get(ticker) != cik:
        return None
    try:
        return load_profile(cache, ticker).sic
    except DataError:
        return None


def _views(cache: Cache) -> dict[str, pd.Series]:
    if not cache.has_frame(VIEWS):
        return {}
    return {
        str(ticker): rows.set_index("month")["views"]
        for ticker, rows in cache.read_frame(VIEWS).groupby("ticker")
    }


def coverage(panel: pd.DataFrame, members: pd.DataFrame, scored: pd.Series) -> list[dict[str, int]]:
    """Count, for each year, the index members and how many of them have a score."""
    counts: dict[int, list[tuple[int, int]]] = {}
    for day, rows in panel.groupby("day"):
        when = pd.Timestamp(str(day))
        total = members_on(members, when.date())["ticker"].nunique()
        counts.setdefault(when.year, []).append((total, int(scored.loc[rows.index].notna().sum())))
    return [
        {
            "year": year,
            "members": round(float(np.mean([total for total, _ in pairs]))),
            "scored": round(float(np.mean([known for _, known in pairs]))),
        }
        for year, pairs in sorted(counts.items())
    ]
