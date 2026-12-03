"""The research desk: downloads what a company report needs, builds it and keeps it.

A report is a dated snapshot. Opening one never downloads or recalculates anything, so it doesn't
change until it is refreshed. The user's own notes are kept in a separate file and survive that.
"""

import contextlib
import json
import shutil
import threading
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tearsheet.daily import latest_session
from tearsheet.data.cache import Cache, write_bytes
from tearsheet.data.claude import Claude
from tearsheet.data.company import (
    INDUSTRIES,
    TREASURY,
    Filing,
    Profile,
    fetch_document,
    load_profile,
    update_industries,
    update_profile,
    update_treasury,
)
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError, NotFoundError
from tearsheet.data.holdings import update_holdings
from tearsheet.data.insiders import raw_name
from tearsheet.data.prices import PriceProvider
from tearsheet.data.reddit import MENTIONS, update_mentions
from tearsheet.data.street import StreetProvider
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.update import update_fundamentals, update_prices
from tearsheet.engine.errors import CancelledError
from tearsheet.research.company import (
    MARKET,
    breakdown_files,
    breakdown_filings,
    build_company_report,
    value_under,
)
from tearsheet.research.dcf import DEFAULT_MULTIPLE, Assumptions, Start
from tearsheet.research.explanation import (
    build_explanation,
    facts_of,
    is_explained,
    store_reasons,
)
from tearsheet.research.filings import insider_filings, report_pairs
from tearsheet.research.financials import load_financials
from tearsheet.research.industry import FINANCE, find_peers, sector_of
from tearsheet.research.opinion import STREET, is_read, store_reading
from tearsheet.research.target import HISTORY_NAME

MOST_PEERS = 15
_INDUSTRIES_DAYS = 90
_TREASURY_DAYS = 1
_PEER_FACTS_DAYS = 7
_PEER_OPINIONS_DAYS = 3
_MENTIONS_DAYS = 0.5
_NEW_MODEL = 4
_OLD_HISTORY = "Its own history"
_OLD_MODEL = (
    "The cash flow model has changed since this report was made. Refresh it to see the new one."
)


@dataclass(frozen=True)
class Notes:
    """What the user adds to a report. `peers` is None while they are chosen automatically."""

    peers: list[str] | None = None
    assumptions: dict[str, float] | None = None
    thesis: str = ""
    catalysts: str = ""
    risks: str = ""
    updated: str | None = None


@dataclass(frozen=True)
class Sources:
    """Where a refresh downloads from, and how it talks to whoever started it."""

    prices: PriceProvider
    sec: EdgarClient
    street: StreetProvider
    claude: Claude | None = None
    """Reads the news and writes the reasons. None if there is no key for it."""
    mentions: Callable[[Cache], None] = update_mentions
    progress: Callable[[str], None] = lambda _: None
    cancel: threading.Event = field(default_factory=threading.Event)

    def step(self, message: str) -> None:
        """Say what comes next, unless the user has cancelled."""
        if self.cancel.is_set():
            raise CancelledError("Cancelled")
        self.progress(message)


class ResearchDesk:
    """Reads and writes company reports under the storage directory."""

    def __init__(self, storage: Path) -> None:
        self._root = storage / "research"
        self._cache = Cache(storage)

    # Reading

    def exists(self, ticker: str) -> bool:
        """Whether there is a report on this company."""
        return self._path(ticker, "report").exists()

    def read(self, ticker: str) -> dict[str, Any]:
        """Return a report together with the user's notes."""
        if not self.exists(ticker):
            raise DataError(f"There is no report on {ticker}")
        # Reports from before these parts existed don't have them.
        report = self._report(ticker)
        if "rating" not in report:
            report["sentiment"] = None
        if report["schema"] < _NEW_MODEL and report["valuation"]["reason"] is None:
            report["valuation"] = {"reason": _OLD_MODEL}
        for method in (report.get("rating") or {}).get("methods", []):
            if method["name"] == _OLD_HISTORY:  # Its detail starts with the multiple.
                method["name"] = f"{HISTORY_NAME} {method['detail'].partition(' ')[0]}"
        parts = {"rating": None, "street": None, "explanation": None}
        return parts | report | {"notes": asdict(self.notes(ticker))}

    def notes(self, ticker: str) -> Notes:
        """Return the user's notes on a company."""
        path = self._path(ticker, "notes")
        if not path.exists():
            return Notes()
        notes = Notes(**json.loads(path.read_text(encoding="utf-8")))
        own = notes.assumptions
        if own is None or "exit_multiple" in own:
            return notes
        # Saved before the model had these.
        added = {
            "first_growth": own["growth"],
            "second_growth": own["growth"],
            "exit_multiple": DEFAULT_MULTIPLE,
        }
        return replace(notes, assumptions=own | added)

    def all(self) -> list[dict[str, Any]]:
        """Return the main figures of every report, by ticker."""
        if not self._root.exists():
            return []
        return [
            {"score": None, "rating": None, "target": None, "upside": None}
            | json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(self._root.glob("*/summary.json"))
        ]

    # Writing

    def refresh(
        self,
        ticker: str,
        sources: Sources,
        peers: Sequence[str] | None = None,
        holdings: bool = False,
    ) -> None:
        """Download what is missing or old, and build the report again.

        `peers` replaces the comparable companies from now on, and an empty list goes back to
        choosing them automatically.
        """
        ticker = normalise_ticker(ticker)
        notes = self.notes(ticker)
        if peers is not None:
            chosen = list(dict.fromkeys(normalise_ticker(peer) for peer in peers))
            chosen = [peer for peer in chosen if peer != ticker][:MOST_PEERS]
            notes = replace(notes, peers=chosen or None)

        profile, others, problems, unread = self._download(ticker, notes.peers, sources)
        if holdings:
            sources.step("Fund holdings")
            update_holdings(self._cache, sources.sec, sources.step)
        sources.step("Building the report")
        report = build_company_report(self._cache, ticker, others, no_reading=unread)
        report["warnings"] += problems
        report["explanation"] = self._explain(ticker, report, sources)
        report["peers_chosen"] = notes.peers is not None
        self._write(ticker, "report", report)
        self._write(ticker, "summary", _summary(report, profile))
        # Read again, because the user may have written something in the meantime.
        self._write(ticker, "notes", asdict(replace(self.notes(ticker), peers=notes.peers)))

    def annotate(
        self,
        ticker: str,
        thesis: str,
        catalysts: str,
        risks: str,
        assumptions: dict[str, float] | None,
    ) -> Notes:
        """Save the user's thesis and their version of the cash flow model."""
        if not self.exists(ticker):
            raise DataError(f"There is no report on {ticker}")
        if assumptions is not None:
            self.value(ticker, assumptions)
        notes = Notes(
            peers=self.notes(ticker).peers,
            assumptions=assumptions,
            thesis=thesis,
            catalysts=catalysts,
            risks=risks,
            updated=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        self._write(ticker, "notes", asdict(notes))
        return notes

    def value(self, ticker: str, assumptions: dict[str, float]) -> dict[str, Any]:
        """Value the company under other assumptions, without saving anything."""
        report = self.read(ticker)
        start = report["valuation"].get("start")
        if start is None:
            raise DataError(f"There is no cash flow model for {ticker}")
        try:
            chosen = Assumptions(**assumptions)
        except ValueError as error:
            raise DataError(str(error)) from error
        return value_under(Start(**start), chosen, report["snapshot"]["price"])

    def delete(self, ticker: str) -> None:
        """Delete a report and the notes on it. Downloaded data stays."""
        if not self.exists(ticker):
            raise DataError(f"There is no report on {ticker}")
        shutil.rmtree(self._path(ticker, "report").parent)

    def _path(self, ticker: str, name: str) -> Path:
        return self._root / normalise_ticker(ticker) / f"{name}.json"

    def _report(self, ticker: str) -> dict[str, Any]:
        report: dict[str, Any] = json.loads(self._path(ticker, "report").read_text("utf-8"))
        return report

    def _write(self, ticker: str, name: str, content: dict[str, Any]) -> None:
        text = json.dumps(content, allow_nan=False, separators=(",", ":"))
        write_bytes(self._path(ticker, name), text.encode())

    # Downloading

    def _download(
        self, ticker: str, peers: Sequence[str] | None, sources: Sources
    ) -> tuple[Profile, list[str], list[str], str | None]:
        """Fetch everything for one report.

        Returns the peers, what went wrong on the way, and why the news wasn't read if it wasn't.
        """
        cache, today = self._cache, datetime.now(UTC).date()
        problems: list[str] = []
        sources.step(f"Prices for {ticker}")
        problems += self._fetch_prices([ticker, MARKET], sources, required=True)
        sources.step(f"Financials of {ticker}")
        problems += self._fetch_financials([ticker], sources, days=0)
        cik = cache.read_companies().get(ticker)
        if cik is None or not cache.has_facts(cik):
            raise DataError(
                f"The SEC has no financial statements for {ticker}. Reports cover companies that "
                "file with the SEC, so not funds or most foreign companies."
            )
        sources.step(f"Filings of {ticker}")
        update_profile(cache, sources.sec, cik)
        profile = load_profile(cache, ticker)
        if not profile.of_form("10-K"):
            raise DataError(
                f"{ticker} hasn't filed a 10-K, the annual report that US companies make. Foreign "
                "companies report in other ways, which aren't supported."
            )

        sources.step("Analysts' ratings and estimates")
        try:
            cache.write_opinion(STREET, ticker, sources.street.fetch(ticker, full=True))
        except DataError as error:
            problems.append(str(error))
        if cache.frame_age_days(TREASURY) > _TREASURY_DAYS:
            try:
                update_treasury(cache)
            except DataError as error:
                problems.append(str(error))
        if peers is None:
            if cache.frame_age_days(INDUSTRIES) > _INDUSTRIES_DAYS:
                sources.step("Industry of every listed company")
                try:
                    update_industries(cache, sources.sec, today)
                except DataError as error:
                    if cache.frame_age_days(INDUSTRIES) == float("inf"):
                        raise
                    problems.append(f"The list of industries couldn't be updated: {error}")
            peers = self._similar(ticker, profile)
        sources.step("Prices of similar companies")
        problems += self._fetch_prices(peers, sources, required=False)
        sources.step("Financials of similar companies")
        problems += self._fetch_financials(peers, sources, days=_PEER_FACTS_DAYS)

        missed, unread = self._fetch_opinions(ticker, peers, sources)
        problems += missed
        missing = self._fetch_filings(profile, sources)
        if missing:
            problems.append(f"{missing} of its filings couldn't be downloaded and are left out.")
        return profile, list(peers), problems, unread

    def _similar(self, ticker: str, profile: Profile) -> list[str]:
        latest = load_financials(self._cache, ticker, datetime.now(UTC).date()).latest
        finance = sector_of(profile.sic) == FINANCE
        size = latest.total_assets if finance else latest.revenue
        return find_peers(
            self._cache.read_frame(INDUSTRIES),
            profile.cik,
            profile.sic,
            size or 0.0,
            "assets" if finance else "revenue",
            industry=(self._cache.read_opinion(STREET, ticker) or {}).get("industry_companies", []),
        )

    def _fetch_prices(
        self, tickers: Sequence[str], sources: Sources, *, required: bool
    ) -> list[str]:
        """Update old prices. Returns what went wrong where older ones are used instead."""
        problems = []
        last = self._cache.price_summary().set_index("ticker")["last"]
        session = latest_session(datetime.now(UTC))
        for ticker in tickers:
            if ticker in last and last[ticker].date() >= session:
                continue
            sources.step(f"Prices for {ticker}")
            (update,) = update_prices(self._cache, sources.prices, [ticker])
            if update.ok:
                continue
            if self._cache.has_prices(ticker):
                problems.append(f"Prices of {ticker} couldn't be updated: {update.message}")
            elif required:
                raise DataError(update.message)
        return problems

    def _fetch_financials(self, tickers: Sequence[str], sources: Sources, days: float) -> list[str]:
        """Update old financials. Returns what went wrong where older ones are used instead."""
        companies = self._cache.read_companies()

        def is_old(ticker: str) -> bool:
            cik = companies.get(ticker)
            return cik is None or self._cache.frame_age_days(f"fundamentals/{cik:010d}") > days

        old = [ticker for ticker in tickers if is_old(ticker)]
        updates = update_fundamentals(self._cache, sources.sec, old) if old else []
        return [
            f"Financials of {update.ticker} couldn't be updated: {update.message}"
            for update in updates
            if not update.ok
        ]

    def _fetch_opinions(
        self, ticker: str, peers: Sequence[str], sources: Sources
    ) -> tuple[list[str], str | None]:
        """Download what analysts and others say, and have the news read.

        All of it is optional. Returns what went wrong, and why the news wasn't read if it wasn't.
        """
        cache = self._cache
        problems = []
        for peer in peers:
            if cache.opinion_age_days(STREET, peer) <= _PEER_OPINIONS_DAYS:
                continue
            sources.step(f"Analysts' ratings and estimates of {peer}")
            # One that was once the subject of a report keeps its details.
            full = "news" in (cache.read_opinion(STREET, peer) or {})
            with contextlib.suppress(DataError):
                cache.write_opinion(STREET, peer, sources.street.fetch(peer, full=full))
        if cache.frame_age_days(MENTIONS) > _MENTIONS_DAYS:
            try:
                sources.mentions(cache)
            except DataError as error:
                problems.append(str(error))
        return problems, self._read_news(ticker, sources)

    def _read_news(self, ticker: str, sources: Sources) -> str | None:
        """Have the headlines read, unless they were already. Returns why that wasn't possible."""
        news = (self._cache.read_opinion(STREET, ticker) or {}).get("news") or []
        if not news:
            return "No recent headlines were found."
        claude = sources.claude
        if claude is None:
            return (
                "Reading the news is off. Set ANTHROPIC_API_KEY in .env to turn it on. "
                "Its weight in the rating goes to the other components."
            )
        now = datetime.now(UTC)
        if is_read(self._cache, ticker, news, claude.model, now):
            return None
        sources.step("Claude is reading the news")
        try:
            reading = claude.read_news(load_profile(self._cache, ticker).name, ticker, news)
        except DataError as error:
            return f"{error}. Its weight in the rating goes to the other components."
        created = now.isoformat(timespec="seconds")
        store_reading(self._cache, ticker, news, reading, claude.model, created)
        return None

    def _explain(
        self, ticker: str, report: dict[str, Any], sources: Sources
    ) -> dict[str, Any] | None:
        """Have the reasons for the rating put into words, unless they already are.

        This is only an extra, so a failure is mentioned in its place.
        """
        claude = sources.claude
        if claude is None or report["rating"]["reason"] is not None:
            return None
        facts = facts_of(report)
        if not is_explained(self._cache, ticker, facts, claude.model):
            sources.step("Claude is writing the reasons")
            try:
                reasons = claude.explain(facts)
            except DataError as error:
                return {"reason": f"{error}."}
            now = datetime.now(UTC).isoformat(timespec="seconds")
            store_reasons(self._cache, ticker, facts, reasons, claude.model, now)
        return build_explanation(self._cache, ticker, report)

    def _fetch_filings(self, profile: Profile, sources: Sources) -> int:
        """Download the filings that are read in full. Returns how many are missing."""
        today, missing = datetime.now(UTC).date(), 0

        def fetch(message: str, filing: Filing, name: str) -> bool:
            sources.step(message)
            try:
                fetch_document(self._cache, sources.sec, filing, name)
            except NotFoundError:
                return False
            return True

        for pair in report_pairs(profile.filings):
            for filing in pair:
                missing += not fetch("Annual and quarterly reports", filing, filing.document)
        message = "Revenue by segment, product and region"
        for filing in breakdown_filings(profile, today):
            instance, labels = breakdown_files(filing)
            if fetch(message, filing, instance):
                any(
                    fetch(message, filing, name) for name in labels
                )  # The first that exists is enough.
        trades = insider_filings(profile.filings, today)
        for number, filing in enumerate(trades, 1):
            message = f"Insider trades ({number} of {len(trades)})"
            missing += not fetch(message, filing, raw_name(filing.document))
        return missing


def _summary(report: dict[str, Any], profile: Profile) -> dict[str, Any]:
    snapshot, valuation = report["snapshot"], report["valuation"]
    checks, rating = report["filings"]["quality"], report["rating"]
    return {
        "ticker": report["ticker"],
        "name": profile.name,
        "sector": snapshot["sector"],
        "created": report["created"],
        "price": snapshot["price"],
        "price_date": snapshot["price_date"],
        "market_cap": snapshot["multiples"]["market_cap"],
        "pe": snapshot["multiples"]["pe"],
        "return_year": snapshot["return_year"],
        "value": valuation["result"]["per_share"] if valuation["reason"] is None else None,
        **{name: rating.get(name) for name in ("rating", "score", "target", "upside")},
        "flags": sum(check["status"] == "flag" for check in checks),
    }
