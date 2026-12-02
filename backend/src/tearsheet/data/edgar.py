"""Company financials from SEC EDGAR."""

import time
from typing import Any

import httpx2
import pandas as pd

from tearsheet.data.errors import NoFundamentalsError, ProviderError

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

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
        payload = self._get(TICKERS_URL)
        return {row["ticker"].upper().replace(".", "-"): row["cik_str"] for row in payload.values()}

    def facts(self, cik: int) -> pd.DataFrame:
        """Return every XBRL value the company has filed, with its filing date."""
        return parse_facts(self._get(FACTS_URL.format(cik=cik)))

    def _get(self, url: str) -> Any:  # noqa: ANN401
        problem = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                time.sleep(self._backoff * 2**attempt)
            time.sleep(max(0.0, self._last_request + _MIN_INTERVAL - time.monotonic()))
            self._last_request = time.monotonic()
            try:
                response = self._http.get(url)
            except httpx2.TransportError as error:
                problem = str(error)
                continue
            if response.status_code == 200:
                return response.json()
            if response.status_code == 404:
                raise NoFundamentalsError("The SEC has no XBRL financials for this company")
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
