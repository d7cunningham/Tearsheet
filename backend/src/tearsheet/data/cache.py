"""Local Parquet cache, read through DuckDB.

Each ticker's prices and each company's filed facts live in one file. Writes go to a
temporary file first, so an interrupted update can't leave a half-written cache.
"""

import gzip
import json
import os
import re
import tempfile
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from tearsheet.data.errors import DataError, NotCachedError


class Cache:
    """Typed access to everything under the storage directory."""

    def __init__(self, root: Path) -> None:
        self.root = root

    # Prices

    def _price_path(self, ticker: str) -> Path:
        return self.root / "prices" / f"{ticker}.parquet"

    def has_prices(self, ticker: str) -> bool:
        """Whether prices for `ticker` have been downloaded."""
        return self._price_path(ticker).exists()

    def write_prices(self, ticker: str, prices: pd.DataFrame) -> None:
        """Replace the stored history, refusing one that has lost data.

        Providers sometimes return a truncated history. Accepting it would silently destroy
        good data.
        """
        if self.has_prices(ticker):
            old = self.read_prices([ticker])
            new_dates = prices["date"]
            overlap = new_dates[new_dates <= old["date"].max()]
            if len(overlap) < 0.99 * len(old):
                raise DataError(
                    f"{ticker}: the new history has {len(overlap)} bars where the cache has "
                    f"{len(old)}. Kept the cached version. Delete "
                    f"{self._price_path(ticker)} to accept the new one."
                )
        _write_parquet(prices, self._price_path(ticker))

    def read_prices(self, tickers: Sequence[str], since: date | None = None) -> pd.DataFrame:
        """Return as-traded prices for `tickers`, with a `ticker` column."""
        missing = [ticker for ticker in tickers if not self.has_prices(ticker)]
        if missing:
            raise NotCachedError(
                f"No cached prices for {', '.join(missing)}. "
                f"Run: tearsheet data update {' '.join(missing)}",
                missing,
            )
        parts = [
            _query(
                "SELECT * FROM read_parquet(?) WHERE date >= ? ORDER BY date",
                str(self._price_path(ticker)),
                since or date(1800, 1, 1),
            )
            for ticker in tickers
        ]
        return pd.concat(
            [part.assign(ticker=ticker) for ticker, part in zip(tickers, parts, strict=True)],
            ignore_index=True,
        )

    def price_summary(self) -> pd.DataFrame:
        """Return the first date, last date and bar count of every cached ticker."""
        folder = self.root / "prices"
        if not folder.exists() or not any(folder.glob("*.parquet")):
            return pd.DataFrame(columns=["ticker", "first", "last", "bars"])
        return _query(
            """
            SELECT parse_filename(filename, true) AS ticker,
                   min(date) AS first, max(date) AS last, count(*) AS bars
            FROM read_parquet(?, filename = true) GROUP BY ALL ORDER BY ticker
            """,
            str(folder / "*.parquet"),
        )

    # Fundamentals

    def _facts_path(self, cik: int) -> Path:
        return self.root / "fundamentals" / f"{cik:010d}.parquet"

    def has_facts(self, cik: int) -> bool:
        """Whether the company's SEC facts have been downloaded."""
        return self._facts_path(cik).exists()

    def write_facts(self, cik: int, facts: pd.DataFrame) -> None:
        """Replace the stored facts for one company."""
        _write_parquet(facts, self._facts_path(cik))

    def read_facts(self, cik: int, tags: Sequence[str]) -> pd.DataFrame:
        """Return every filed value of the given XBRL tags for one company."""
        return _query(
            'SELECT * FROM read_parquet(?) WHERE list_contains(?, tag) ORDER BY tag, filed, "end"',
            str(self._facts_path(cik)),
            list(tags),
        )

    def write_factors(self, factors: pd.DataFrame) -> None:
        """Store daily factor returns."""
        _write_parquet(factors, self.root / "factors.parquet")

    def read_factors(self) -> pd.DataFrame | None:
        """Return daily factor returns indexed by date, or None if never downloaded."""
        path = self.root / "factors.parquet"
        if not path.exists():
            return None
        return _query("SELECT * FROM read_parquet(?) ORDER BY date", str(path)).set_index("date")

    def _company_path(self) -> Path:
        return self.root / "companies.json"

    def write_companies(self, ciks: dict[str, int]) -> None:
        """Store the SEC's ticker to company number mapping."""
        path = self._company_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(ciks, sort_keys=True), encoding="utf-8")
        os.replace(temporary, path)

    def read_companies(self) -> dict[str, int]:
        """Return the ticker to company number mapping, empty if never downloaded."""
        path = self._company_path()
        if not path.exists():
            return {}
        companies: dict[str, int] = json.loads(path.read_text(encoding="utf-8"))
        return companies

    def write_without_financials(self, tickers: set[str]) -> None:
        """Store the tickers the SEC has no financials for, such as ETFs."""
        path = self.root / "no_financials.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(sorted(tickers)), encoding="utf-8")
        os.replace(temporary, path)

    def read_without_financials(self) -> set[str]:
        """Return the tickers the SEC was found to have no financials for."""
        path = self.root / "no_financials.json"
        if not path.exists():
            return set()
        return set(json.loads(path.read_text(encoding="utf-8")))

    def has_frame(self, name: str) -> bool:
        """Whether a reference table has been stored."""
        return (self.root / f"{name}.parquet").exists()

    def write_frame(self, name: str, frame: pd.DataFrame) -> None:
        """Store a reference table, such as the list of industries."""
        _write_parquet(frame, self.root / f"{name}.parquet")

    def read_frame(self, name: str) -> pd.DataFrame:
        """Return a reference table."""
        return _query("SELECT * FROM read_parquet(?)", str(self.root / f"{name}.parquet"))

    def frame_age_days(self, name: str) -> float:
        """Return the days since a reference table was stored, or infinity without one."""
        path = self.root / f"{name}.parquet"
        return (time.time() - path.stat().st_mtime) / 86_400 if path.exists() else float("inf")

    # What analysts, the press and other investors say. Each is a JSON object.

    def _opinion_path(self, kind: str, ticker: str) -> Path:
        return self.root / kind / f"{ticker}.json"

    def write_opinion(self, kind: str, ticker: str, content: dict[str, Any]) -> None:
        """Store analyst data (`street`) or a reading of the news (`news`) about a company."""
        text = json.dumps(content, allow_nan=False)
        write_bytes(self._opinion_path(kind, ticker), text.encode())

    def read_opinion(self, kind: str, ticker: str) -> dict[str, Any] | None:
        """Return what was stored, or None."""
        path = self._opinion_path(kind, ticker)
        if not path.exists():
            return None
        content: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return content

    def opinion_age_days(self, kind: str, ticker: str) -> float:
        """Return the days since it was stored, or infinity if it never was."""
        path = self._opinion_path(kind, ticker)
        return (time.time() - path.stat().st_mtime) / 86_400 if path.exists() else float("inf")

    # Companies and their filings

    def write_profile(self, cik: int, profile: dict[str, Any]) -> None:
        """Store a company's details and list of filings."""
        write_bytes(self.root / "companies" / f"{cik:010d}.json", json.dumps(profile).encode())

    def profile_age_days(self, cik: int) -> float:
        """Return the days since a company's details were stored, or infinity without them."""
        path = self.root / "companies" / f"{cik:010d}.json"
        return (time.time() - path.stat().st_mtime) / 86_400 if path.exists() else float("inf")

    def read_profile(self, cik: int) -> dict[str, Any] | None:
        """Return a company's details and list of filings, or None if never downloaded."""
        path = self.root / "companies" / f"{cik:010d}.json"
        if not path.exists():
            return None
        profile: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return profile

    def _document_path(self, cik: int, accession: str, name: str) -> Path:
        # Names come from the SEC, and become part of a path.
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", f"{accession}_{name}")
        return self.root / "filings" / f"{cik:010d}" / f"{safe}.gz"

    def write_document(self, cik: int, accession: str, name: str, content: bytes) -> None:
        """Store a file of a filing. Filings never change, so this is kept for good."""
        write_bytes(self._document_path(cik, accession, name), gzip.compress(content, 6))

    def read_document(self, cik: int, accession: str, name: str) -> bytes | None:
        """Return a file of a filing, or None if never downloaded."""
        path = self._document_path(cik, accession, name)
        return gzip.decompress(path.read_bytes()) if path.exists() else None

    def _counts_path(self, cik: int) -> Path:
        return self.root / "score" / "tone" / f"{cik:010d}.json"

    def write_count(self, cik: int, accession: str, count: dict[str, int]) -> None:
        """Store the word counts of a filing."""
        counts = self._counts(cik) | {accession: count}
        write_bytes(self._counts_path(cik), json.dumps(counts).encode())

    def read_count(self, cik: int, accession: str) -> dict[str, int] | None:
        """Return the word counts of a filing, or None if it was never counted."""
        return self._counts(cik).get(accession)

    def _counts(self, cik: int) -> dict[str, dict[str, int]]:
        path = self._counts_path(cik)
        if not path.exists():
            return {}
        counts: dict[str, dict[str, int]] = json.loads(path.read_text(encoding="utf-8"))
        return counts


def write_bytes(path: Path, content: bytes) -> None:
    """Replace a file in one step, so that it is never half-written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _query(sql: str, *parameters: Any) -> pd.DataFrame:  # noqa: ANN401
    with duckdb.connect() as connection:
        return connection.execute(sql, list(parameters)).df()


def _write_parquet(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(handle)
    try:
        with duckdb.connect() as connection:
            connection.register("frame", frame)
            target = name.replace("'", "''")  # COPY doesn't accept a bound parameter here.
            connection.execute(f"COPY frame TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
