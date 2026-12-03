"""Who a company is, what it has filed, and the industry and size of every other company."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx2
import numpy as np
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import NotCachedError, NotFoundError, ProviderError
from tearsheet.data.successions import PREDECESSORS

INDUSTRIES = "industries"
TREASURY = "treasury"

_DATASETS = "https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets"
_TREASURY_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"

# Companies use one of these for total revenue.
_REVENUE_TAGS = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax")

# The rest, such as a bank's thousands of structured note prospectuses, isn't used.
_FORMS = ("10-K", "10-Q", "8-K", "4")

_MOST_PAGES = 12
_ANNUAL_REPORTS = 4


@dataclass(frozen=True)
class Filing:
    """One filing. `document` is the name of its main file."""

    cik: int
    accession: str
    form: str
    filed: date
    period: date | None
    items: str
    document: str


@dataclass(frozen=True)
class Profile:
    """A company as the SEC describes it, with its filings from newest to oldest."""

    cik: int
    name: str
    sic: int | None
    industry: str
    exchange: str
    filings: list[Filing]

    def of_form(self, *forms: str, before: date | None = None) -> list[Filing]:
        """Return filings of the given forms, newest first."""
        return [f for f in self.filings if f.form in forms and (before is None or f.filed < before)]


def update_profile(cache: Cache, client: EdgarClient, cik: int) -> None:
    """Download a company's details and recent filings.

    The SEC lists the latest thousand, which for a large bank is a few weeks of them. Older pages
    are read until there are enough annual reports.
    """
    payload = client.submissions(f"CIK{cik:010d}.json")
    rows = _all_filings(client, cik, payload, [])
    for earlier in PREDECESSORS.get(cik, ()):
        if _has_enough(rows):
            break
        older = _all_filings(client, earlier, client.submissions(f"CIK{earlier:010d}.json"), rows)
        # An old entity can keep filing as a subsidiary.
        rows += [row for row in older if not rows or row["filed"] < rows[-1]["filed"]]
    sic = str(payload.get("sic") or "")
    cache.write_profile(
        cik,
        {
            "name": payload["name"],
            "sic": int(sic) if sic.isdigit() else None,
            "industry": payload.get("sicDescription") or "",
            "exchange": next((e for e in payload.get("exchanges", []) if e), ""),
            "filings": rows,
        },
    )


def _all_filings(
    client: EdgarClient, cik: int, payload: dict[str, Any], known: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rows = _filings(cik, payload["filings"]["recent"])
    for page in payload["filings"]["files"][:_MOST_PAGES]:
        if _has_enough(known + rows):
            break
        rows += _filings(cik, client.submissions(page["name"]))
    return rows


def _has_enough(rows: list[dict[str, Any]]) -> bool:
    return len([row for row in rows if row["form"] == "10-K"]) >= _ANNUAL_REPORTS


def load_profile(cache: Cache, ticker: str) -> Profile:
    """Return a downloaded company profile."""
    cik = cache.read_companies().get(ticker)
    stored = cache.read_profile(cik) if cik is not None else None
    if cik is None or stored is None:
        raise NotCachedError(f"No company details for {ticker}", [ticker])
    filings = [
        Filing(
            row["cik"],
            row["accession"],
            row["form"],
            date.fromisoformat(row["filed"]),
            date.fromisoformat(row["period"]) if row["period"] else None,
            row["items"],
            row["document"],
        )
        for row in stored.pop("filings")
    ]
    return Profile(cik=cik, filings=filings, **stored)


def fetch_document(cache: Cache, client: EdgarClient, filing: Filing, name: str) -> bytes:
    """Return a file of a filing, downloading it the first time."""
    content = cache.read_document(filing.cik, filing.accession, name)
    if content is None:
        content = client.document(filing.cik, filing.accession, name)
        cache.write_document(filing.cik, filing.accession, name, content)
    return content


def _filings(cik: int, table: dict[str, list[Any]]) -> list[dict[str, Any]]:
    columns = ("accessionNumber", "form", "filingDate", "reportDate", "items", "primaryDocument")
    names = ("accession", "form", "filed", "period", "items", "document")
    return [
        {"cik": cik} | dict(zip(names, row, strict=True))
        for row in zip(*(table[column] for column in columns), strict=True)
        if row[1] in _FORMS
    ]


# Industries


def update_industries(cache: Cache, client: EdgarClient, today: date) -> None:
    """Download every company's industry code and size.

    The codes are in one small file inside the SEC's quarterly data sets, which can be read without
    downloading the rest.
    """
    page = client.page(_DATASETS)
    archives = re.findall(r'href="([^"]+/\d{4}q\d\.zip)"', page)[:2]
    if not archives:
        raise ProviderError("The SEC's list of financial data sets has changed its layout")
    codes: dict[int, tuple[str, int]] = {}
    for link in reversed(archives):  # The newest last, so that it wins.
        with client.archive(f"https://www.sec.gov{link}") as archive:
            text = archive.read("sub.txt").decode("utf-8", errors="replace")
        for row in csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
            if row["sic"].isdigit() and row["form"].startswith("10-"):  # Not foreign companies.
                codes[int(row["cik"])] = (row["name"], int(row["sic"]))

    revenue: dict[int, float] = {}
    assets: dict[int, float] = {}
    for year in (today.year - 2, today.year - 1):
        for tag in _REVENUE_TAGS:
            for cik, value in _frame(client, tag, f"CY{year}").items():
                # A company may tag a part of its revenue with one of these, so the larger counts.
                revenue[cik] = (
                    max(value, revenue.get(cik, 0.0)) if year == today.year - 1 else value
                )
        assets |= _frame(client, "Assets", f"CY{year}Q4I")

    tickers: dict[int, str] = {}
    for ticker, cik in client.companies().items():  # Each company's main share class comes first.
        tickers.setdefault(cik, ticker)
    rows = [
        (cik, tickers[cik], name, sic, revenue.get(cik, np.nan), assets.get(cik, np.nan))
        for cik, (name, sic) in codes.items()
        if cik in tickers
    ]
    columns = ["cik", "ticker", "name", "sic", "revenue", "assets"]
    cache.write_frame(INDUSTRIES, pd.DataFrame(rows, columns=columns))


def _frame(client: EdgarClient, tag: str, period: str) -> dict[int, float]:
    try:
        return client.frame(tag, period)
    except NotFoundError:
        return {}


# Interest rates


def update_treasury(cache: Cache) -> None:
    """Download the 10-year US Treasury yield from the Federal Reserve's public database."""
    try:
        response = httpx2.get(_TREASURY_URL, timeout=30, follow_redirects=True)
        response.raise_for_status()
        table = pd.read_csv(io.StringIO(response.text), names=["date", "rate"], header=0)
    except (httpx2.HTTPError, ValueError) as error:
        raise ProviderError(f"Couldn't download Treasury yields ({error})") from error
    table["date"] = pd.to_datetime(table["date"])
    table["rate"] = pd.to_numeric(table["rate"], errors="coerce") / 100
    table = table.dropna()
    if table.empty:
        raise ProviderError("The Treasury yield file was empty")
    cache.write_frame(TREASURY, table)


def treasury_yield(cache: Cache, as_of: date) -> float | None:
    """Return the 10-year Treasury yield known on a date, as a fraction."""
    if not cache.has_frame(TREASURY):
        return None
    table = cache.read_frame(TREASURY)
    known = table[table["date"] < pd.Timestamp(as_of)]
    return float(known["rate"].iloc[-1]) if len(known) else None
