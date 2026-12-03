"""What large investment managers own, from the SEC's quarterly Form 13F data sets.

Managers with over $100 million of US shares report their holdings 45 days after each quarter. The
SEC publishes all reports of a quarter as one archive of about 100 MB. Two quarters are kept, which
is enough to see what changed.

Holdings are listed by CUSIP, a commercial code without a free directory. The SEC's lists of failed
deliveries show both codes, so they serve as one.
"""

import csv
import io
import math
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError, ProviderError

QUARTERS = 2
CUSIPS = "cusips"

_ARCHIVES = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
_FAILS = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
_FAILS_FILES = 18  # Two a month, so back to before the earlier quarter.
_CHUNK = 1 << 22
_DEADLINE = timedelta(days=45)


@dataclass(frozen=True)
class Holding:
    """One manager's shares in one company, now and a quarter earlier.

    `before` is None if the manager filed no report at all then, so that its absence isn't taken for
    a purchase.
    """

    manager: str
    shares: float
    before: float | None


@dataclass(frozen=True)
class Ownership:
    """Every holding in one company by managers that reported for the latest quarter."""

    quarter: date
    previous: date
    holdings: list[Holding]


def update_holdings(
    cache: Cache, client: EdgarClient, progress: Callable[[str], None] = lambda _: None
) -> list[date]:
    """Download the latest two quarters, if they aren't stored yet. Returns their dates."""
    links = re.findall(r'href="([^"]+form13f\.zip)"', client.page(_ARCHIVES))[:QUARTERS]
    if len(links) < QUARTERS:
        raise ProviderError("The SEC's list of 13F data sets has changed its layout")
    stored = _index(cache)
    for number, link in enumerate(links, 1):
        name = Path(link).stem
        if name in stored:
            continue
        progress(f"Fund holdings, quarter {number} of {QUARTERS}. This can take a few minutes")
        with (
            tempfile.TemporaryDirectory(dir=cache.root) as folder,
            client.archive(f"https://www.sec.gov{link}") as archive,
        ):
            for member in ("SUBMISSION.tsv", "COVERPAGE.tsv", "INFOTABLE.tsv"):
                inside = next(n for n in archive.namelist() if n.endswith(member))
                with archive.open(inside) as source, Path(folder, member).open("wb") as target:
                    shutil.copyfileobj(source, target, _CHUNK)
            quarter, table = summarise(Path(folder))
        cache.write_frame(f"holdings/{name}", table)
        stored[name] = quarter
    kept = {Path(link).stem: stored[Path(link).stem] for link in links}
    cache.write_frame(
        "holdings/index", pd.DataFrame(list(kept.items()), columns=["file", "quarter"])
    )
    for path in (cache.root / "holdings").glob("*.parquet"):
        if path.stem not in (*kept, "index"):
            path.unlink()
    progress("Security codes")
    _update_cusips(cache, client)
    return list(kept.values())


def summarise(folder: Path) -> tuple[date, pd.DataFrame]:
    """Total each manager's shares per company for the quarter that most reports cover.

    A restatement replaces a manager's earlier report, and a "new holdings" amendment adds to it.
    """
    with duckdb.connect() as connection:
        for name in ("SUBMISSION", "COVERPAGE", "INFOTABLE"):
            path = str(folder / f"{name}.tsv").replace("'", "''")
            connection.execute(
                f"CREATE VIEW {name} AS SELECT * FROM read_csv('{path}', delim='\t', header=true, "
                "all_varchar=true, quote='', ignore_errors=true)"
            )
        connection.execute("""
            CREATE TABLE reports AS
            SELECT s.ACCESSION_NUMBER AS accession, s.CIK AS cik,
                   strptime(s.PERIODOFREPORT, '%d-%b-%Y')::DATE AS quarter,
                   strptime(s.FILING_DATE, '%d-%b-%Y')::DATE AS filed,
                   c.FILINGMANAGER_NAME AS manager, coalesce(c.AMENDMENTTYPE, '') AS amendment
            FROM SUBMISSION s JOIN COVERPAGE c USING (ACCESSION_NUMBER)
            WHERE s.SUBMISSIONTYPE LIKE '13F-HR%'
        """)
        row = connection.execute("SELECT mode(quarter) FROM reports").fetchone()
        if row is None or row[0] is None:
            raise ProviderError("A 13F data set is empty")
        quarter: date = row[0]
        table = connection.execute(
            """
            WITH current AS (
                SELECT *, max(CASE WHEN amendment <> 'NEW HOLDINGS' THEN (filed, accession) END)
                          OVER (PARTITION BY cik) AS latest
                FROM reports WHERE quarter = ?
            ), used AS (
                SELECT * FROM current
                WHERE (filed, accession) = latest
                   OR (amendment = 'NEW HOLDINGS'
                       AND (latest IS NULL OR (filed, accession) > latest))
            )
            SELECT upper(i.CUSIP) AS cusip, u.cik, any_value(u.manager) AS manager,
                   sum(i.SSHPRNAMT::DOUBLE) AS shares
            FROM INFOTABLE i JOIN used u ON u.accession = i.ACCESSION_NUMBER
            WHERE i.SSHPRNAMTTYPE = 'SH' AND coalesce(i.PUTCALL, '') = ''
            GROUP BY 1, 2 HAVING shares > 0 ORDER BY 1, 2
            """,
            [quarter],
        ).df()
    return quarter, table


def load_ownership(
    cache: Cache, ticker: str, splits: list[tuple[date, float]], today: date
) -> Ownership | None:
    """Return who owns a company, or None if the data isn't downloaded or doesn't cover it.

    Holdings are put in today's shares, so a split doesn't look like buying. A company gets a new
    code when it reorganises, and managers switch at different times, so all its codes are added up.
    """
    stored = sorted(_index(cache).items(), key=lambda item: item[1])
    if len(stored) < QUARTERS or not cache.has_frame(CUSIPS):
        return None
    codes = cache.read_frame(CUSIPS)
    found = codes.loc[codes["symbol"] == ticker.replace("-", ""), "cusip"].tolist()
    if not found:
        return None
    (old_file, old), (new_file, new) = stored[-QUARTERS:]
    if today < new + _DEADLINE:
        return None

    def scale(quarter: date) -> float:
        return math.prod(split for day, split in splits if quarter < day <= today)

    old_path, new_path = (
        str(cache.root / "holdings" / f"{name}.parquet") for name in (old_file, new_file)
    )
    with duckdb.connect() as connection:
        rows = connection.execute(
            """
            WITH held AS (
                SELECT cik, manager, shares * ? AS shares, true AS now FROM read_parquet(?)
                WHERE list_contains(?, cusip)
                UNION ALL
                SELECT cik, manager, shares * ?, false FROM read_parquet(?)
                WHERE list_contains(?, cusip)
            )
            SELECT arg_max(manager, now), coalesce(sum(shares) FILTER (now), 0),
                   CASE WHEN cik IN (SELECT cik FROM read_parquet(?))
                        THEN coalesce(sum(shares) FILTER (NOT now), 0) END
            FROM held WHERE cik IN (SELECT cik FROM read_parquet(?))
            GROUP BY cik ORDER BY 2 DESC, 3 DESC, 1
            """,
            [scale(new), new_path, found, scale(old), old_path, found, old_path, new_path],
        ).fetchall()
    return Ownership(new, old, [Holding(*row) for row in rows]) if rows else None


def _index(cache: Cache) -> dict[str, date]:
    if not cache.has_frame("holdings/index"):
        return {}
    table = cache.read_frame("holdings/index")
    return {
        file: pd.Timestamp(quarter).date()
        for file, quarter in zip(table["file"], table["quarter"], strict=True)
    }


def _update_cusips(cache: Cache, client: EdgarClient) -> None:
    links = re.findall(r'href="([^"]+cnsfails[^"]+\.zip)"', client.page(_FAILS))[:_FAILS_FILES]
    seen: set[tuple[str, str]] = set()
    for link in links:
        with client.archive(f"https://www.sec.gov{link}") as archive:
            text = archive.read(archive.namelist()[0]).decode("latin-1")
        seen.update(parse_fails(text))
    if not seen:
        raise DataError("No security codes were found")
    cache.write_frame(CUSIPS, pd.DataFrame(sorted(seen), columns=["symbol", "cusip"]))


def parse_fails(text: str) -> list[tuple[str, str]]:
    """Return (symbol, CUSIP) pairs from a list of failed deliveries."""
    rows = csv.reader(io.StringIO(text), delimiter="|", quoting=csv.QUOTE_NONE)
    return [(row[2].replace(".", ""), row[1]) for row in rows if len(row) > 3 and len(row[1]) == 9]
