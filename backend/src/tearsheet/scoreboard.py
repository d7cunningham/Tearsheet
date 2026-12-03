"""The investibility score of every S&P 500 company, and the test of it on the past.

Scores and tests are files that stay as they are until they are made again.
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.report import to_json
from tearsheet.backtests import Workspace, load_benchmark
from tearsheet.daily import latest_session
from tearsheet.data.attention import VIEWS, fetch_views, views_frame
from tearsheet.data.cache import Cache, write_bytes
from tearsheet.data.company import (
    INDUSTRIES,
    load_profile,
    update_industries,
    update_profile,
)
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_market
from tearsheet.data.membership import MEMBERS, members_on, update_members
from tearsheet.data.prices import PriceProvider
from tearsheet.data.tone import (
    HISTORY,
    WORDS,
    annual_reports,
    count_filing,
    load_words,
    read_count,
    update_history,
    update_words,
)
from tearsheet.data.update import update_factors, update_fundamentals, update_prices
from tearsheet.data.wikimedia import WikimediaClient
from tearsheet.engine.market import MARKET_FIELDS, Market
from tearsheet.research.industry import is_consumer
from tearsheet.research.panel import (
    LATEST,
    build_panel,
    counted_tone,
    coverage,
    published_tone,
)
from tearsheet.research.score import COMPONENTS, EXPERIMENTAL, MEASURES, score, weights
from tearsheet.research.study import decision_days, run_study, score_panel

SCHEMA = 1
BENCHMARK = "SPY"
FIRST_DAY = date(2012, 1, 1)
"""Companies began filing machine-readable accounts between 2009 and 2011."""

_MISSING = "score/missing"
_WORDS_DAYS = 180
_INDUSTRIES_DAYS = 90
_MEMBERS_DAYS = 1
_FACTS_DAYS = 7
_PROFILE_DAYS = 7
_VIEWS_DAYS = 14
_RETRY_DAYS = 90
_FORMER_DAYS = 365
_LEAST_SCORED = 100
_BATCH = 20


@dataclass(frozen=True)
class ScoreSources:
    """Where an update downloads from. `step` reports progress and raises if cancelled."""

    prices: PriceProvider
    sec: EdgarClient
    wikimedia: WikimediaClient
    step: Callable[[str], None] = lambda _: None


class Scoreboard:
    """Reads and writes scores under the storage directory."""

    def __init__(self, space: Workspace) -> None:
        self._space = space
        self._cache: Cache = space.cache

    # Reading

    def overview(self) -> dict[str, Any]:
        """Return the method, today's scores and the tests. What doesn't exist yet is None."""
        return {
            "method": describe_method(),
            "holdout_start": self._space.holdout_start,
            "board": self._read("board"),
            "study": self._read("study"),
            "holdout": self._read("holdout"),
        }

    def _read(self, name: str) -> dict[str, Any] | None:
        path = self._space.storage / "score" / f"{name}.json"
        if not path.exists():
            return None
        content: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return content

    def _write(self, name: str, content: dict[str, Any]) -> None:
        text = json.dumps(to_json(content), allow_nan=False, separators=(",", ":"))
        write_bytes(self._space.storage / "score" / f"{name}.json", text.encode())

    # Today's scores

    def update(self, sources: ScoreSources, now: datetime) -> dict[str, Any]:
        """Download what is missing or old, and score every current member."""
        problems = _Downloads(self._cache, sources, now).run()
        step = sources.step
        panel = build_panel(
            self._cache,
            [now.date()],
            counted_tone(self._cache),
            lambda done, total: step(f"Scoring companies ({done} of {total})"),
        )
        if len(panel) < _LEAST_SCORED:
            raise DataError(
                f"Only {len(panel)} companies could be measured, which is too few to compare. "
                + " ".join(problems[:3])
            )
        self._cache.write_frame(LATEST, panel)
        found = score(panel, weights())
        rows = [
            {
                "ticker": row["ticker"],
                "name": row["name"],
                "sector": row["sector"],
                "score": found.total[i],
                "standing": found.standing[i],
                "parts": {part.name: found.parts.loc[i, part.name] for part in COMPONENTS},
            }
            for i, row in zip(panel.index, panel.to_dict("records"), strict=True)
            if np.isfinite(found.total[i])
        ]
        members = members_on(self._cache.read_frame(MEMBERS), now.date())
        board = {
            "schema": SCHEMA,
            "created": now.isoformat(timespec="seconds"),
            "as_of": now.date(),
            "members": int(members["ticker"].nunique()),
            "companies": sorted(rows, key=lambda row: -row["score"]),
            "problems": problems,
        }
        self._write("board", board)
        return {"scored": len(rows)}

    # The past

    def study(
        self, now: datetime, holdout: bool = False, step: Callable[[str], None] = lambda _: None
    ) -> dict[str, Any]:
        """Test the score on the past, either before the holdout or only in it."""
        cache, lock = self._cache, self._space.holdout_start
        if not cache.has_frame(MEMBERS) or not cache.has_frame(LATEST):
            raise DataError("Download the score data first")
        start = lock if holdout else FIRST_DAY
        end = now.date() if holdout else lock - timedelta(days=1)
        notes = []
        if holdout:
            uses = self._space.log.record_holdout("Investibility score", _fingerprint())
            notes.append(
                "This is the first look at the holdout for the score. It only counts once."
                if uses == 1
                else f"This is look number {uses} at the holdout for this version of the score."
            )
        step("Loading prices")
        # The trading days come from SPY, which has no gaps.
        calendar = load_market(cache, [BENCHMARK], start, end, since=start - timedelta(days=30))
        days = [calendar.dates[bar].item() for bar in decision_days(calendar)]
        panel = build_panel(
            cache,
            days,
            published_tone(cache),
            lambda done, total: step(f"Measuring companies as they were ({done} of {total})"),
        )
        if panel.empty:
            raise DataError("There is no data to test the score on")
        market = self._market(sorted(set(panel["ticker"])), calendar, start, end)
        panel = panel[panel["day"] >= pd.Timestamp(market.dates[market.first_bar])]
        curve = pd.Series(0.0, index=pd.DatetimeIndex(market.dates[market.first_bar :]))
        benchmark, missing = load_benchmark(cache, BENCHMARK, curve)
        if not cache.has_frame(HISTORY):
            notes.append("There is no filing tone, because its data isn't downloaded.")
        content = run_study(
            panel.reset_index(drop=True),
            market,
            benchmark.curve if benchmark else None,
            cache.read_factors(),
            step,
        )
        panel = panel.reset_index(drop=True)
        scored = score_panel(panel, weights())["total"]
        content |= {
            "schema": SCHEMA,
            "created": now.isoformat(timespec="seconds"),
            "holdout": holdout,
            "coverage": coverage(panel, cache.read_frame(MEMBERS), scored),
            "warnings": [*notes, *missing],
        }
        self._write("holdout" if holdout else "study", content)
        return {"start": str(content["start"]), "end": str(content["end"])}

    def _market(self, tickers: list[str], calendar: Market, start: date, end: date) -> Market:
        """Load all prices, on the trading days of the benchmark only.

        Yahoo sometimes has a price for a day on which the market was closed.
        """
        market = load_market(
            self._cache, tickers, start, end, since=start - timedelta(days=30), align=False
        )
        rows = np.isin(market.dates, calendar.dates)
        fields: dict[str, Any] = {
            name: np.ascontiguousarray(getattr(market, name)[rows]) for name in MARKET_FIELDS
        }
        return Market(dates=market.dates[rows], tickers=market.tickers, **fields)


class _Downloads:
    """Fetches what an update needs. One company's failure doesn't stop the others."""

    def __init__(self, cache: Cache, sources: ScoreSources, now: datetime) -> None:
        self._cache = cache
        self._from = sources
        self._now = now
        self._today = now.date()
        self._problems: list[str] = []

    def run(self) -> list[str]:
        """Download everything. Returns what went wrong."""
        step, cache = self._from.step, self._cache
        step("Members of the index")
        self._shared(MEMBERS, _MEMBERS_DAYS, lambda: update_members(cache, self._from.wikimedia))
        step("Industry of every listed company")
        self._shared(
            INDUSTRIES,
            _INDUSTRIES_DAYS,
            lambda: update_industries(cache, self._from.sec, self._today),
        )
        step("Word lists")
        self._shared(WORDS, _WORDS_DAYS, lambda: update_words(cache))
        step("Word counts of past filings (190 MB)")
        self._shared(HISTORY, _WORDS_DAYS, lambda: update_history(cache), needed=False)

        members = cache.read_frame(MEMBERS)
        members = members[~(members["end"] < pd.Timestamp(FIRST_DAY))]
        now = members[members["end"].isna()]
        current = list(dict.fromkeys(now["ticker"]))
        former = [t for t in dict.fromkeys(members["ticker"]) if t not in set(current)]
        self._prices([BENCHMARK, *current], former)
        self._count_failures(update_factors(cache).ok, "Factor returns couldn't be updated.")
        self._financials(current, former)
        self._tone(current)
        self._views(members, set(current))
        return self._problems

    def _shared(
        self, name: str, days: float, update: Callable[[], None], needed: bool = True
    ) -> None:
        """Refresh a table that all companies need, or carry on with the older one."""
        if self._cache.frame_age_days(name) <= days:
            return
        try:
            update()
        except DataError as error:
            if needed and not self._cache.has_frame(name):
                raise
            self._problems.append(str(error))

    def _count_failures(self, ok: bool, message: str) -> None:
        if not ok:
            self._problems.append(message)

    def _prices(self, current: list[str], former: list[str]) -> None:
        cache, session = self._cache, latest_session(self._now)
        last = cache.price_summary().set_index("ticker")["last"]
        missing = self._missing()
        wanted = [t for t in current if t not in last or last[t].date() < session]
        # Those that were taken over have no new prices, and often none at all.
        ended = session - timedelta(days=30)
        wanted += [
            t
            for t in former
            if (t in last and ended < last[t].date() < session)
            or (t not in last and t not in missing)
        ]
        failed: list[str] = []
        gone: list[str] = []
        for number, ticker in enumerate(wanted, 1):
            self._from.step(f"Prices ({number} of {len(wanted)})")
            (update,) = update_prices(cache, self._from.prices, [ticker])
            if not update.ok:
                (failed if ticker in current else gone).append(ticker)
        self._report(failed, "Prices couldn't be updated for")
        if gone:
            rows = pd.DataFrame({"ticker": gone, "day": pd.Timestamp(self._today).as_unit("s")})
            kept = missing.items()
            older = pd.DataFrame(
                {"ticker": [t for t, _ in kept], "day": [d for _, d in kept]}
            ).astype({"day": "datetime64[s]"})
            cache.write_frame(_MISSING, pd.concat([older, rows], ignore_index=True))

    def _missing(self) -> dict[str, pd.Timestamp]:
        """Return former members that had no prices when last asked for, not long ago."""
        if not self._cache.has_frame(_MISSING):
            return {}
        table = self._cache.read_frame(_MISSING)
        recent = table[table["day"] >= pd.Timestamp(self._today) - pd.Timedelta(days=_RETRY_DAYS)]
        return dict(zip(recent["ticker"], recent["day"], strict=True))

    def _financials(self, current: list[str], former: list[str]) -> None:
        cache, companies = self._cache, self._cache.read_companies()

        def is_old(ticker: str, days: float) -> bool:
            cik = companies.get(ticker)
            return cik is None or cache.frame_age_days(f"fundamentals/{cik:010d}") > days

        wanted = [t for t in current if is_old(t, _FACTS_DAYS)]
        wanted += [
            t
            for t in former
            if cache.has_prices(t) and (t in companies or not companies) and is_old(t, _FORMER_DAYS)
        ]
        failed = []
        for start in range(0, len(wanted), _BATCH):
            self._from.step(f"Financials from the SEC ({start} of {len(wanted)})")
            batch = wanted[start : start + _BATCH]
            updates = update_fundamentals(cache, self._from.sec, batch)
            failed += [update.ticker for update in updates if not update.ok]
        self._report(failed, "Financials couldn't be updated for")

    def _tone(self, current: list[str]) -> None:
        """Count the words of the last two annual reports of every member."""
        cache, words = self._cache, load_words(self._cache)
        companies = cache.read_companies()
        failed: list[str] = []
        for number, ticker in enumerate(current, 1):
            cik = companies.get(ticker)
            if cik is None or words is None:
                continue
            self._from.step(f"Wording of annual reports ({number} of {len(current)})")
            try:
                if cache.profile_age_days(cik) > _PROFILE_DAYS:
                    update_profile(cache, self._from.sec, cik)
                for filing in annual_reports(load_profile(cache, ticker).filings)[:2]:
                    if read_count(cache, filing) is None:
                        content = cache.read_document(
                            filing.cik, filing.accession, filing.document
                        ) or self._from.sec.document(filing.cik, filing.accession, filing.document)
                        count_filing(cache, words, filing, content)
            except DataError:
                failed.append(ticker)
        self._report(failed, "The latest annual report couldn't be read for")

    def _views(self, members: pd.DataFrame, current: set[str]) -> None:
        """Download how often the articles about consumer companies are read."""
        cache = self._cache
        if cache.frame_age_days(VIEWS) <= _VIEWS_DAYS:
            return
        companies = cache.read_companies()
        industries = cache.read_frame(INDUSTRIES)
        codes = dict(zip(industries["cik"].tolist(), industries["sic"].tolist(), strict=True))
        latest = members.drop_duplicates("ticker", keep="last")
        articles = {
            str(row["ticker"]): str(row["article"])
            for row in latest.to_dict("records")
            if row["article"]
            and cache.has_prices(str(row["ticker"]))
            and is_consumer(codes.get(companies.get(str(row["ticker"]), 0)))
        }
        tables, failed = [], []
        for number, (ticker, article) in enumerate(articles.items(), 1):
            self._from.step(f"Readers of Wikipedia articles ({number} of {len(articles)})")
            try:
                views = fetch_views(self._from.wikimedia, article, self._today)
            except DataError:
                failed.append(ticker)
                continue
            if len(views):
                tables.append(views_frame(ticker, article, views))
        self._report(failed, "Article views couldn't be updated for")
        if tables and len(failed) < len(articles) / 10:  # Otherwise the older table is better.
            cache.write_frame(VIEWS, pd.concat(tables, ignore_index=True))

    def _report(self, failed: list[str], message: str) -> None:
        if failed:
            names = ", ".join(failed[:10]) + (
                f" and {len(failed) - 10} more" if failed[10:] else ""
            )
            self._problems.append(f"{message} {names}.")


def describe_method() -> dict[str, Any]:
    """Return every component and measure with its weight."""
    return {
        "components": [
            asdict(part) | {"experimental": part == EXPERIMENTAL}
            for part in (*COMPONENTS, EXPERIMENTAL)
        ],
        "measures": [asdict(measure) for measure in MEASURES],
    }


def _fingerprint() -> str:
    """Return the method as text, so that a changed method counts as a new version."""
    return json.dumps(describe_method(), sort_keys=True)
