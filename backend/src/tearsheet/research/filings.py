"""The filing analysis part of a company report: wording, insiders, owners, events, earnings."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

from tearsheet.data.cache import Cache
from tearsheet.data.company import Filing, Profile
from tearsheet.data.errors import ProviderError
from tearsheet.data.filing_text import (
    DISCUSSION,
    RISK_FACTORS,
    Section,
    find_sections,
    read_paragraphs,
)
from tearsheet.data.holdings import Holding, Ownership, load_ownership
from tearsheet.data.insiders import InsiderTrade, parse_form4, raw_name
from tearsheet.research.financials import Financials
from tearsheet.research.quality import check_quality
from tearsheet.research.textdiff import compare_text

_YEAR = timedelta(days=365)
_SAME_QUARTER = timedelta(days=20)
_MOST_FORM4 = 150
_SHOWN_CHANGES = 40
_SHOWN_TRADES = 25
_SHOWN_OWNERS = 12

_TITLES = {RISK_FACTORS: "Risk factors", DISCUSSION: "Management discussion"}

# https://www.sec.gov/files/form8-k.pdf
_EVENTS = {
    "1.01": "Signed a major agreement",
    "1.02": "Ended a major agreement",
    "1.03": "Bankruptcy or receivership",
    "1.05": "Cybersecurity incident",
    "2.01": "Completed a purchase or sale of assets",
    "2.02": "Results of operations",
    "2.03": "Took on a major debt",
    "2.04": "A debt became due early",
    "2.05": "Costs of closing or restructuring operations",
    "2.06": "Major impairment",
    "3.01": "Listing at risk, or moved",
    "3.02": "Sold shares privately",
    "3.03": "Changed shareholders' rights",
    "4.01": "Changed auditor",
    "4.02": "Withdrew earlier accounts",
    "5.01": "Change of control",
    "5.02": "Directors or senior officers changed",
    "5.03": "Changed its bylaws or fiscal year",
    "5.07": "Shareholder vote results",
    "5.08": "Director nominations",
    "7.01": "Statement to investors",
    "8.01": "Other event",
}
# Attachments, which every filing has.
_IGNORED = ("9.01",)


def build_filings(
    cache: Cache,
    profile: Profile,
    ticker: str,
    financials: Financials,
    splits: list[tuple[date, float]],
    today: date,
    finance: bool,
) -> dict[str, Any]:
    """Build everything that is read from the filings themselves."""
    known = [f for f in profile.filings if f.filed <= today]
    return {
        "texts": [
            compared
            for new, old in report_pairs(known)
            if (compared := _compare(cache, new, old)) is not None
        ],
        "insiders": _insiders(cache, known, today),
        "ownership": _ownership(load_ownership(cache, ticker, splits, today), financials.shares),
        "events": _events(known, today),
        "quality": [asdict(c) for c in check_quality(financials.years, known, today, finance)],
    }


def filing_link(filing: Filing, document: str | None = None) -> str:
    """Return the public address of a filing."""
    folder = filing.accession.replace("-", "")
    name = filing.document if document is None else document
    return f"https://www.sec.gov/Archives/edgar/data/{filing.cik}/{folder}/{name}"


# Wording


def report_pairs(filings: Sequence[Filing]) -> list[tuple[Filing, Filing]]:
    """Return the latest annual and quarterly report, each with the one from a year earlier.

    Comparing the same quarter of two years avoids differences that are only seasonal.
    """
    pairs = []
    for form in ("10-K", "10-Q"):
        reports = [f for f in filings if f.form == form and f.period is not None]
        if not reports or reports[0].period is None:
            continue
        target = reports[0].period - _YEAR
        earlier = [f for f in reports[1:] if f.period and abs(f.period - target) <= _SAME_QUARTER]
        if earlier:
            pairs.append((reports[0], earlier[0]))
    return pairs


def _compare(cache: Cache, new: Filing, old: Filing) -> dict[str, Any] | None:
    after, before = _sections(cache, new), _sections(cache, old)
    if after is None or before is None:
        return None
    sections, skipped = [], []
    for name, title in _TITLES.items():
        if name not in after or name not in before:
            skipped.append(title)
            continue
        result = compare_text(before[name].paragraphs, after[name].paragraphs)
        sections.append(
            {
                "name": title,
                "total_changes": len(result.changes),
                **asdict(result),
                "changes": [asdict(change) for change in result.changes[:_SHOWN_CHANGES]],
            }
        )
    return {
        "form": new.form,
        "filed": new.filed,
        "period": new.period,
        "previous_filed": old.filed,
        "link": filing_link(new),
        "previous_link": filing_link(old),
        "sections": sections,
        "skipped": skipped,
    }


def _sections(cache: Cache, filing: Filing) -> dict[str, Section] | None:
    content = cache.read_document(filing.cik, filing.accession, filing.document)
    return None if content is None else find_sections(read_paragraphs(content))


# Insiders


def insider_filings(filings: Sequence[Filing], today: date) -> list[Filing]:
    """Return the Form 4 filings of the past year, newest first, up to a limit."""
    recent = [f for f in filings if f.form == "4" and today - _YEAR <= f.filed <= today]
    return recent[:_MOST_FORM4]


def _insiders(cache: Cache, filings: Sequence[Filing], today: date) -> dict[str, Any]:
    listed = insider_filings(filings, today)
    trades: list[tuple[InsiderTrade, Filing]] = []
    read = 0
    for filing in listed:
        content = cache.read_document(filing.cik, filing.accession, raw_name(filing.document))
        if content is None:
            continue
        try:
            trades += [(trade, filing) for trade in parse_form4(content, filing.cik)]
        except ProviderError:
            continue
        read += 1

    def total(side: int) -> dict[str, Any]:
        chosen = [trade for trade, _ in trades if trade.shares * side > 0]
        return {
            "people": len({trade.owner for trade in chosen}),
            "trades": len(chosen),
            "value": sum(abs(trade.value or 0.0) for trade in chosen),
            "planned_value": sum(abs(trade.value or 0.0) for trade in chosen if trade.planned),
        }

    largest = sorted(trades, key=lambda item: -abs(item[0].value or 0.0))[:_SHOWN_TRADES]
    return {
        "since": listed[-1].filed if len(listed) == _MOST_FORM4 else today - _YEAR,
        "filings": read,
        "bought": total(1),
        "sold": total(-1),
        "trades": [
            asdict(trade)
            | {"value": trade.value, "link": filing_link(filing, raw_name(filing.document))}
            for trade, filing in sorted(largest, key=lambda item: item[0].day, reverse=True)
        ],
    }


# Owners


def _ownership(found: Ownership | None, shares: float) -> dict[str, Any] | None:
    if found is None:
        return None
    holdings = found.holdings
    # Changes can only be seen for managers that reported for both quarters.
    both = [(h, h.before) for h in holdings if h.before is not None]
    total = sum(h.shares for h in holdings)
    before = sum(earlier for _, earlier in both)

    def rows(chosen: Sequence[Holding]) -> list[dict[str, Any]]:
        return [
            asdict(h)
            | {
                "change": None if h.before is None else h.shares - h.before,
                "part": h.shares / shares,
            }
            for h in chosen[:_SHOWN_OWNERS]
        ]

    moved = sorted(((h.shares - earlier, h) for h, earlier in both), key=lambda item: -item[0])
    return {
        "quarter": found.quarter,
        "previous": found.previous,
        "managers": sum(h.shares > 0 for h in holdings),
        "part": total / shares,
        "growth": sum(h.shares for h, _ in both) / before - 1 if before else None,
        "new": sum(earlier == 0 for _, earlier in both),
        "gone": sum(h.shares == 0 for h in holdings),
        "largest": rows([h for h in holdings if h.shares > 0]),
        "buyers": rows([h for change, h in moved if change > 0]),
        "sellers": rows([h for change, h in reversed(moved) if change < 0]),
    }


# Events


def _events(filings: Sequence[Filing], today: date) -> list[dict[str, Any]]:
    """List the past year's 8-K filings. An item number says what each one is about."""
    rows = []
    for filing in filings:
        if filing.form != "8-K" or not today - _YEAR <= filing.filed <= today:
            continue
        items = [item for item in filing.items.split(",") if item and item not in _IGNORED]
        rows.append(
            {
                "filed": filing.filed,
                "events": [_EVENTS.get(item, f"Item {item}") for item in items] or ["Exhibits"],
                "link": filing_link(filing),
            }
        )
    return rows
