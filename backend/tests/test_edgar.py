"""EDGAR client behaviour, against a fake server."""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from tearsheet.data.edgar import EdgarClient, parse_facts
from tearsheet.data.errors import NoFundamentalsError, ProviderError


def client(handler: Callable[[httpx2.Request], httpx2.Response]) -> EdgarClient:
    return EdgarClient("Test test@example.com", httpx2.MockTransport(handler), backoff=0)


def test_contact_is_required() -> None:
    with pytest.raises(ProviderError, match="TEARSHEET_SEC_USER_AGENT"):
        EdgarClient(None)


def test_companies_and_user_agent() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.headers["User-Agent"] == "Test test@example.com"
        return httpx2.Response(200, json={"0": {"cik_str": 1067983, "ticker": "BRK.B"}})

    assert client(handler).companies() == {"BRK-B": 1067983}


def test_temporary_failures_are_retried() -> None:
    statuses = iter([503, 429, 200])
    edgar = client(lambda _: httpx2.Response(next(statuses), json={}))
    assert edgar.companies() == {}


@pytest.mark.parametrize(
    ("status", "error"), [(403, ProviderError), (404, NoFundamentalsError), (500, ProviderError)]
)
def test_permanent_failures(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        client(lambda _: httpx2.Response(status)).facts(1)


def test_parse_keeps_every_filing_and_drops_impossible_dates() -> None:
    def fact(end: str, value: float, filed: str) -> dict[str, Any]:
        return {"end": end, "val": value, "accn": "x", "form": "10-K", "filed": filed}

    facts = [
        fact("2022-12-31", 1, "2023-02-01"),
        fact("2022-12-31", 2, "2024-02-01"),
        fact("0201-12-31", 3, "2024-02-01"),
    ]
    frame = parse_facts({"facts": {"us-gaap": {"Assets": {"units": {"USD": facts}}}}})
    assert frame["value"].tolist()[:2] == [1, 2]
    assert frame["start"].isna().all()


def test_parse_empty() -> None:
    with pytest.raises(NoFundamentalsError):
        parse_facts({"facts": {}})
