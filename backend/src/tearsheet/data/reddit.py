"""How often stocks are mentioned on Reddit's investing forums, counted by ApeWisdom.

Its free interface only lists what was mentioned in the last day, so a company that isn't on
the list had next to no mentions.
"""

from typing import Any

import httpx2
import pandas as pd

from tearsheet.data.cache import Cache
from tearsheet.data.errors import ProviderError
from tearsheet.data.tickers import normalise_ticker

MENTIONS = "reddit"
_URL = "https://apewisdom.io/api/v1.0/filter/all-stocks/page/{page}"
_MOST_PAGES = 15


def update_mentions(cache: Cache, transport: httpx2.BaseTransport | None = None) -> None:
    """Download the mentions of the last day."""
    rows: list[tuple[str, int, int, int]] = []
    page, pages = 1, 1
    with httpx2.Client(timeout=20, transport=transport) as client:
        while page <= min(pages, _MOST_PAGES):
            try:
                response = client.get(_URL.format(page=page))
                response.raise_for_status()
                content: dict[str, Any] = response.json()
                pages = int(content["pages"])
                rows += [
                    (
                        str(row["ticker"]),
                        int(row["rank"]),
                        int(row["mentions"]),
                        int(row["mentions_24h_ago"] or 0),
                    )
                    for row in content["results"]
                ]
            except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
                raise ProviderError(f"Reddit mentions couldn't be updated ({error})") from error
            page += 1
    columns = ["ticker", "rank", "mentions", "before"]
    cache.write_frame(MENTIONS, pd.DataFrame(rows, columns=columns))


def mentions_of(cache: Cache, ticker: str) -> dict[str, Any] | None:
    """Return how often a company was mentioned in the last day, and in the day before."""
    if not cache.has_frame(MENTIONS):
        return None
    table = cache.read_frame(MENTIONS)
    names = {ticker, normalise_ticker(ticker).replace("-", ".")}
    found = table[table["ticker"].isin(names)]
    if found.empty:
        return {"mentions": 0, "before": 0, "rank": None}
    row = found.iloc[0]
    return {name: int(row[name]) for name in ("mentions", "before", "rank")}
