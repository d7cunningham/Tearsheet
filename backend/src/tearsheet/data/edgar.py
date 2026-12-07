"""Company financials and filings from SEC EDGAR."""

import io
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx2
import pandas as pd

from tearsheet.data.errors import NoFundamentalsError, NotFoundError, ProviderError

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{name}"
FRAME_URL = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"

FACT_COLUMNS = ["taxonomy", "tag", "unit", "start", "end", "value", "accession", "form", "filed"]

_FACT_KEYS = ("start", "end", "val", "accn", "form", "filed")

_MIN_INTERVAL = 0.15  # The SEC allows 10 requests a second. This stays under 7.
_ATTEMPTS = 4


class EdgarClient:
    """Rate-limited EDGAR client."""

    def __init__(
        self,
        user_agent: str | None,
        transport: httpx2.BaseTransport | None = None,
        backoff: float = 1.0,
    ) -> None:
        if not user_agent:
            raise ProviderError(
                "The SEC requires a contact. Add a line like this to .env:\n"
                '  TEARSHEET_SEC_USER_AGENT="Your Name you@example.com"'
            )
        self._http = httpx2.Client(
            headers={"User-Agent": user_agent}, timeout=30, transport=transport
        )
        self._backoff = backoff
        self._last_request = 0.0

    def companies(self) -> dict[str, int]:
        """Return the SEC's current ticker to company number (CIK) mapping."""
        payload = self._fetch(TICKERS_URL).json()
        return {row["ticker"].upper().replace(".", "-"): row["cik_str"] for row in payload.values()}

    def listings(self) -> pd.DataFrame:
        """Return every listed company's ticker, number and name. `rank` is 0 for the largest."""
        rows = list(self._fetch(TICKERS_URL).json().values())
        return pd.DataFrame(
            {
                "ticker": [row["ticker"].upper().replace(".", "-") for row in rows],
                "cik": [row["cik_str"] for row in rows],
                "name": [row["title"] for row in rows],
                "rank": range(len(rows)),
            }
        )

    def facts(self, cik: int) -> pd.DataFrame:
        """Return every XBRL value the company has filed, with its filing date."""
        try:
            return parse_facts(self._fetch(FACTS_URL.format(cik=cik)).json())
        except NotFoundError:
            raise NoFundamentalsError("The SEC has no XBRL financials for this company") from None

    def submissions(self, name: str) -> dict[str, Any]:
        """Return a company's details and filings, or an older page of its filings."""
        payload: dict[str, Any] = self._fetch(SUBMISSIONS_URL.format(name=name)).json()
        return payload

    def document(self, cik: int, accession: str, name: str) -> bytes:
        """Return one file of a filing."""
        folder = accession.replace("-", "")
        return self._fetch(ARCHIVE_URL.format(cik=cik, folder=folder, name=name)).content

    def frame(self, tag: str, period: str) -> dict[int, float]:
        """Return what every company reported for one tag and period, by company number."""
        rows = self._fetch(FRAME_URL.format(tag=tag, period=period)).json()["data"]
        return {row["cik"]: float(row["val"]) for row in rows}

    def page(self, url: str) -> str:
        """Return a web page."""
        return self._fetch(url).text

    @contextmanager
    def archive(self, url: str) -> Iterator[zipfile.ZipFile]:
        """Open a zip file without downloading all of it."""
        with (
            io.BufferedReader(_RemoteFile(self, url), 1 << 22) as file,
            zipfile.ZipFile(file) as archive,
        ):
            yield archive

    def _fetch(self, url: str, span: tuple[int, int] | None = None) -> httpx2.Response:
        problem = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                time.sleep(self._backoff * 2**attempt)
            time.sleep(max(0.0, self._last_request + _MIN_INTERVAL - time.monotonic()))
            self._last_request = time.monotonic()
            try:
                headers = {"Range": f"bytes={span[0]}-{span[1]}"} if span else {}
                response = self._http.get(url, headers=headers)
            except httpx2.TransportError as error:
                problem = str(error)
                continue
            if response.status_code == (206 if span else 200):
                return response
            if response.status_code == 404:
                raise NotFoundError(f"The SEC has nothing at {url}")
            if response.status_code == 403:
                raise ProviderError(
                    "The SEC refused the request (403). Check that TEARSHEET_SEC_USER_AGENT "
                    "has a name and a real contact email. If it does, wait 10 minutes: the "
                    "SEC also answers this way when its rate limit is exceeded."
                )
            problem = f"HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                break
        raise ProviderError(f"SEC request failed: {problem} for {url}")


class _RemoteFile(io.RawIOBase):
    """A file on the SEC's server that is read piece by piece."""

    def __init__(self, client: EdgarClient, url: str) -> None:
        self._client = client
        self._url = url
        self._at = 0
        first = client._fetch(url, (0, 0))
        self._size = int(first.headers["Content-Range"].rpartition("/")[2])

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._at

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self._at, io.SEEK_END: self._size}[whence]
        self._at = start + offset
        return self._at

    def readinto(self, buffer: Any) -> int:  # noqa: ANN401
        if self._at >= self._size or not len(buffer):
            return 0
        end = min(self._at + len(buffer), self._size) - 1
        content = self._client._fetch(self._url, (self._at, end)).content
        buffer[: len(content)] = content
        self._at += len(content)
        return len(content)


def parse_facts(payload: dict[str, Any]) -> pd.DataFrame:
    """Flatten a `companyfacts` response to one row per filed value.

    The same period appears once for every filing that reported it. All are kept: they show
    what was known at each date, including before a restatement.
    """
    rows = [
        (taxonomy, tag, unit, *(fact.get(key) for key in _FACT_KEYS))
        for taxonomy, tags in payload.get("facts", {}).items()
        for tag, body in tags.items()
        for unit, facts in body["units"].items()
        for fact in facts
    ]
    if not rows:
        raise NoFundamentalsError("The SEC has no XBRL financials for this company")
    frame = pd.DataFrame(rows, columns=FACT_COLUMNS)
    for column in ("start", "end", "filed"):
        # A few filings contain impossible dates, such as the year 0201.
        frame[column] = pd.to_datetime(frame[column], errors="coerce").astype("datetime64[s]")
    frame["value"] = frame["value"].astype(float)
    return frame.dropna(subset=["end", "filed"]).reset_index(drop=True)
