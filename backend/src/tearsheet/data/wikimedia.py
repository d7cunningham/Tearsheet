"""Wikipedia articles, from the official free API."""

import time

import httpx2

from tearsheet.data.errors import NotFoundError, ProviderError

# Wikimedia asks tools to name themselves. Nothing about the user is sent.
_AGENT = "Tearsheet/0.1 (personal research tool)"
_WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
_PAUSE = 0.1
_ATTEMPTS = 3


class WikimediaClient:
    """Reads Wikipedia articles."""

    def __init__(self, transport: httpx2.BaseTransport | None = None, backoff: float = 2.0) -> None:
        self._http = httpx2.Client(
            headers={"User-Agent": _AGENT}, timeout=30, transport=transport, follow_redirects=True
        )
        self._backoff = backoff

    def wikitext(self, page: str) -> str:
        """Return the source of an article."""
        payload = self._get(
            _WIKIPEDIA,
            {
                "action": "parse",
                "page": page,
                "prop": "wikitext",
                "redirects": "1",
                "format": "json",
                "formatversion": "2",
            },
        ).json()
        if "parse" not in payload:
            raise ProviderError(f"Wikipedia has no article {page!r}")
        return str(payload["parse"]["wikitext"])

    def _get(self, url: str, params: dict[str, str] | None = None) -> httpx2.Response:
        problem = ""
        for attempt in range(_ATTEMPTS):
            time.sleep(self._backoff * 2**attempt if attempt else _PAUSE)
            try:
                response = self._http.get(url, params=params)
            except httpx2.TransportError as error:
                problem = str(error)
                continue
            if response.status_code == 200:
                return response
            if response.status_code == 404:
                raise NotFoundError(f"Wikimedia has nothing at {url}")
            problem = f"HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                break
        raise ProviderError(f"Wikimedia request failed: {problem}")
