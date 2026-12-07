"""Company reports from start to finish, against a fake SEC, and the API in front of them."""

import io
import json
import os
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tearsheet.api import companies
from tearsheet.api.app import create_app
from tearsheet.config import Settings, get_settings
from tearsheet.daily import latest_session
from tearsheet.data.cache import Cache
from tearsheet.data.company import INDUSTRIES, TREASURY, update_industries
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError, ProviderError
from tearsheet.data.reddit import MENTIONS
from tearsheet.data.street import main_figures
from tearsheet.desk import ResearchDesk, Sources
from tearsheet.engine.errors import CancelledError
from tests.test_api import finish
from tests.test_edgar import client as edgar
from tests.test_filings import form4, instance, sentence
from tests.test_prices import price_frame
from tests.test_street import HEADLINES, fake_claude

TODAY = datetime.now(UTC).date()
LAST = (TODAY - timedelta(days=60)).year - 1  # The last year with an annual report.
TICKERS = {"AAA": 1, "BBB": 2, "CCC": 3, "DDD": 4, "BANK": 5, "FORE": 6, "LEND": 7, "SAVE": 8}
PEERS = ["BBB", "CCC", "BANK", "LEND", "SAVE"]
SIC = {1: 3571, 2: 3571, 3: 3571, 4: 3571, 5: 6021, 6: 3571, 7: 6021, 8: 6021}


class FakePrices:
    """Four years of prices up to the last day of trading."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def fetch(self, ticker: str) -> pd.DataFrame:
        self.asked.append(ticker)
        if ticker == "DDD":
            raise ProviderError("DDD: Yahoo has no prices for this ticker")
        noise = np.random.default_rng(len(ticker) + ord(ticker[0])).normal(0.0004, 0.01, 1000)
        days = pd.bdate_range(end=latest_session(datetime.now(UTC)), periods=1000)
        return price_frame((50 * np.exp(noise.cumsum())).tolist(), str(days[0].date()))


def facts(cik: int) -> dict[str, Any]:
    flows = {
        "Revenues": 1000,
        "OperatingIncomeLoss": 200,
        "NetIncomeLoss": 150,
        "NetCashProvidedByUsedInOperatingActivities": 180,
        "PaymentsToAcquirePropertyPlantAndEquipment": 40,
        "DepreciationDepletionAndAmortization": 30,
    }
    stocks = {"Assets": 2000, "StockholdersEquity": 800, "LongTermDebtNoncurrent": 300}

    def rows(value: float, flow: bool) -> list[dict[str, Any]]:
        return [
            ({"start": f"{y}-01-01"} if flow else {})
            | {"end": f"{y}-12-31", "val": value * cik * 1.1 ** (y - LAST), "accn": str(y)}
            | {"form": "10-K", "filed": f"{y + 1}-01-02"}
            for y in range(LAST - 3, LAST + 1)
        ]

    gaap = {tag: {"units": {"USD": rows(value, flow=True)}} for tag, value in flows.items()}
    gaap |= {tag: {"units": {"USD": rows(value, flow=False)}} for tag, value in stocks.items()}
    count = {
        "end": f"{LAST}-12-31",
        "val": 20,
        "accn": "s",
        "form": "10-K",
        "filed": f"{LAST}-12-31",
    }
    shares = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [count]}}}
    return {"facts": {"us-gaap": gaap, "dei": shares}}


def submissions(cik: int) -> dict[str, Any]:
    recent = str(TODAY - timedelta(days=30))
    rows = [
        ("8-K", recent, "", "2.02,9.01", "event.htm"),
        ("4", recent, "", "", "xslF345X05/trade.xml"),
        ("10-K", f"{LAST}-02-01", f"{LAST - 1}-12-31", "", "new.htm"),
        ("10-K", f"{LAST - 1}-02-01", f"{LAST - 2}-12-31", "", "old.htm"),
        *[("10-K", f"{y}-02-01", f"{y - 1}-12-31", "", "gone.htm") for y in (LAST - 2, LAST - 3)],
    ]
    if cik == TICKERS["FORE"]:
        rows = [("6-K", recent, "", "", "a.htm")]
    names = ("form", "filingDate", "reportDate", "items", "primaryDocument")
    table = {
        name: list(column) for name, column in zip(names, zip(*rows, strict=True), strict=True)
    }
    table["accessionNumber"] = [f"{n:010d}-25-000001" for n in range(len(rows))]
    return {
        "name": f"Company {cik}",
        "sic": str(SIC[cik]),
        "sicDescription": "Things",
        "exchanges": ["NYSE"],
        "filings": {"recent": table, "files": []},
    }


def report_text(extra: str) -> bytes:
    paragraphs = ["Item 1A. Risk Factors", sentence(200), extra, "Item 2. Properties"]
    return "".join(f"<p>{text}</p>" for text in paragraphs).encode()


def sec(request: httpx2.Request) -> httpx2.Response:
    path = request.url.path
    name = path.rpartition("/")[2]
    if name == "company_tickers.json":
        rows = {
            t: {"ticker": t, "cik_str": cik, "title": f"Maker of {t}"} for t, cik in TICKERS.items()
        }
        return httpx2.Response(200, json=rows)
    if "companyfacts" in path:
        return httpx2.Response(200, json=facts(int(name[3:13])))
    if "submissions" in path:
        return httpx2.Response(200, json=submissions(int(name[3:13])))
    cik = path.split("/")[4]
    documents = {
        "new.htm": report_text("We now depend on a single supplier for nearly all our parts."),
        "old.htm": report_text("We once had several suppliers and could choose between them."),
        "new_htm.xml": instance(
            ("", "", 100),
            ("StatementBusinessSegmentsAxis", "BigMember", 60),
            ("StatementBusinessSegmentsAxis", "SmallMember", 40),
        ),
        "trade.xml": form4(("S", "40", "12.5"), issuer=cik),
    }
    content = documents.get(name)
    return httpx2.Response(200, content=content) if content else httpx2.Response(404)


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tearsheet.data.edgar._MIN_INTERVAL", 0.0)


@pytest.fixture
def desk(tmp_path: Path) -> ResearchDesk:
    cache = Cache(tmp_path)
    rows = [
        (cik, t, f"{t} Inc", SIC[cik], cik * 1000.0, cik * 2000.0) for t, cik in TICKERS.items()
    ]
    columns = ["cik", "ticker", "name", "sic", "revenue", "assets"]
    cache.write_frame(INDUSTRIES, pd.DataFrame(rows, columns=columns).query("ticker != 'FORE'"))
    yields = {"date": [pd.Timestamp(TODAY - timedelta(days=3))], "rate": [0.045]}
    cache.write_frame(TREASURY, pd.DataFrame(yields))
    return ResearchDesk(tmp_path)


class FakeStreet:
    """Analysts who like a company more the later its first letter comes."""

    def __init__(self, news: int = 5) -> None:
        self.asked: list[str] = []
        self.news = news

    def fetch(self, ticker: str, *, full: bool) -> dict[str, Any]:
        self.asked.append(ticker)
        if ticker == "BBB":
            raise ProviderError("BBB: no analyst data from Yahoo")
        likes = (ord(ticker[0]) - ord("A")) / 10
        trend = pd.DataFrame({"current": [5.0 + likes], "90daysAgo": [5.0]}, index=["+1y"])
        info = {
            "epsCurrentYear": 5.0,
            "forwardEps": 5.5,
            "targetMeanPrice": 70 + 10 * likes,
            "recommendationMean": 2 - likes,
            "numberOfAnalystOpinions": 9,
        }
        details: dict[str, Any] = {
            name: []
            for name in ("counts", "actions", "estimates", "surprises", "industry_companies")
        }
        news = [
            row | {"day": str(TODAY), "link": "https://x.com"} for row in HEADLINES[: self.news]
        ]
        more = details | {"next_earnings": None, "industry": "Things", "news": news}
        return main_figures(info, trend) | (more if full else {})


def no_mentions(_: Cache) -> None:
    raise ProviderError("Reddit mentions couldn't be updated")


def sources(prices: FakePrices | None = None, server: EdgarClient | None = None) -> Sources:
    return Sources(prices or FakePrices(), server or edgar(sec), FakeStreet(), mentions=no_mentions)


def test_report_from_start_to_finish(desk: ResearchDesk) -> None:
    desk.refresh("aaa", sources())
    report = desk.read("AAA")
    assert (report["name"], report["snapshot"]["sector"]) == ("Company 1", "Technology")
    assert [row["ticker"] for row in report["comps"]["rows"]] == ["BBB", "CCC"]
    assert any(warning.startswith("DDD is left out") for warning in report["warnings"])

    valuation = report["valuation"]
    assert valuation["capital"]["risk_free"] == 0.045
    assert valuation["assumptions"]["growth"] == pytest.approx(0.1)
    values = [case["per_share"] for case in valuation["scenarios"]]
    assert values == sorted(values)

    (split,) = report["business"]["breakdowns"]
    assert [(row["name"], row["values"]) for row in split["rows"]] == [
        ("Big", [60]),
        ("Small", [40]),
    ]
    (compared,) = report["filings"]["texts"]
    assert compared["sections"][0]["total_changes"] == 2
    assert compared["skipped"] == ["Management discussion"]
    assert report["filings"]["insiders"]["sold"]["value"] == 500
    assert report["filings"]["events"][0]["events"] == ["Results of operations"]
    assert report["filings"]["ownership"] is None  # Only downloaded on request.
    assert desk.all()[0]["value"] == pytest.approx(valuation["result"]["per_share"])


def test_fresh_data_is_not_downloaded_again(desk: ResearchDesk) -> None:
    desk.refresh("AAA", sources())
    urls: list[str] = []

    def watched(request: httpx2.Request) -> httpx2.Response:
        urls.append(str(request.url))
        return sec(request)

    prices = FakePrices()
    desk.refresh("AAA", sources(prices=prices, server=edgar(watched)))
    assert prices.asked == ["DDD"]
    # Its own figures and list of filings, but not its peers' or any filing it already has.
    assert len([url for url in urls if "companyfacts" in url]) == 1
    found = ("new.htm", "old.htm", "new_htm.xml", "trade.xml")
    assert not [url for url in urls if url.endswith(found)]


def test_chosen_peers_and_notes_survive_a_refresh(desk: ResearchDesk) -> None:
    desk.refresh("AAA", sources(), peers=["ccc", "AAA", "CCC"])
    base = desk.read("AAA")["valuation"]["assumptions"]
    desk.annotate("AAA", "Cheap", "Earnings", "Margins fall", base | {"growth": 0.05})
    desk.refresh("AAA", sources())
    report = desk.read("AAA")
    assert [row["ticker"] for row in report["comps"]["rows"]] == ["CCC"]
    assert report["peers_chosen"] is True
    assert (report["notes"]["thesis"], report["notes"]["assumptions"]["growth"]) == ("Cheap", 0.05)
    desk.refresh("AAA", sources(), peers=[])
    assert len(desk.read("AAA")["comps"]["rows"]) == 2


def test_a_thesis_saved_during_a_refresh_is_kept(desk: ResearchDesk) -> None:
    desk.refresh("AAA", sources())

    def progress(message: str) -> None:
        if message == "Building the report":
            desk.annotate("AAA", "Written meanwhile", "", "", None)

    desk.refresh("AAA", replace(sources(), progress=progress), peers=["BBB"])
    assert desk.notes("AAA").thesis == "Written meanwhile"
    assert desk.notes("AAA").peers == ["BBB"]


def test_data_that_could_not_be_updated_is_pointed_out(desk: ResearchDesk, tmp_path: Path) -> None:
    desk.refresh("AAA", sources())
    os.utime(tmp_path / f"{INDUSTRIES}.parquet", (0, 0))

    def broken(request: httpx2.Request) -> httpx2.Response:
        down = "companyfacts" in request.url.path or "data-sets" in request.url.path
        return httpx2.Response(500) if down else sec(request)

    desk.refresh("AAA", sources(server=edgar(broken)))
    warnings = " ".join(desk.read("AAA")["warnings"])
    assert "Financials of AAA couldn't be updated" in warnings
    assert "The list of industries couldn't be updated" in warnings


# The rating and what others say


def test_a_report_rates_the_company(desk: ResearchDesk) -> None:
    desk.refresh("AAA", sources(), peers=PEERS)
    report = desk.read("AAA")
    rating = report["rating"]
    assert rating["reason"] is None
    assert rating["target"] == pytest.approx(report["snapshot"]["price"] * (1 + rating["upside"]))
    names = [method["name"] for method in rating["methods"]]
    assert "Cash flow model" in names
    assert sum(method["weight"] for method in rating["methods"]) == pytest.approx(1)
    (listed,) = desk.all()
    assert [listed[k] for k in ("rating", "target")] == [rating["rating"], rating["target"]]
    assert report["street"]["target"] == 70
    assert "news" not in report["street"]
    # Analysts and Reddit are optional, so one that fails is only mentioned if it is about AAA.
    assert "Reddit mentions couldn't be updated" in report["warnings"]
    assert not any("BBB: no analyst data" in warning for warning in report["warnings"])


def test_without_a_key_the_news_has_no_weight(desk: ResearchDesk) -> None:
    desk.refresh("AAA", sources(), peers=PEERS)
    report = desk.read("AAA")
    assert "ANTHROPIC_API_KEY" in report["sentiment"]["reason"]
    news = next(p for p in report["rating"]["components"] if p["name"] == "news")
    assert (news["score"], news["weight"], news["usual_weight"]) == (None, 0, 0.1)


def test_news_is_read_once_and_counts(desk: ResearchDesk) -> None:
    claude, requests = fake_claude()
    chosen = replace(sources(), claude=claude)
    for _ in range(2):
        desk.refresh("AAA", chosen, peers=PEERS)
    # One for the news and one for the reasons. Neither is paid for twice while nothing changes.
    assert len(requests) == 2
    report = desk.read("AAA")
    assert report["explanation"]["rating"] == ["It is simple."]
    news = next(p for p in report["rating"]["components"] if p["name"] == "news")
    assert (news["score"], news["weight"]) == (report["sentiment"]["score"], pytest.approx(0.1))

    desk.refresh("AAA", replace(chosen, street=FakeStreet(news=0)))
    assert desk.read("AAA")["sentiment"] == {"reason": "No recent headlines were found."}


def test_a_failed_reading_never_shows_an_older_one(desk: ResearchDesk) -> None:
    desk.refresh("AAA", replace(sources(), claude=fake_claude()[0]))
    broken = fake_claude(status=401)[0]
    broken.model = "another-model"  # So that the last reading can't be used again.
    desk.refresh("AAA", replace(sources(), claude=broken))
    assert "didn't accept the API key" in desk.read("AAA")["sentiment"]["reason"]


def test_reasons_are_only_an_extra(desk: ResearchDesk) -> None:
    desk.refresh("AAA", sources(), peers=PEERS)
    assert desk.read("AAA")["explanation"] is None
    desk.refresh("AAA", replace(sources(), claude=fake_claude(status=429)[0]))
    report = desk.read("AAA")
    assert "limit" in report["explanation"]["reason"]
    assert report["rating"]["reason"] is None


def test_older_reports_get_the_new_name_of_a_method(desk: ResearchDesk, tmp_path: Path) -> None:
    desk.refresh("AAA", sources(), peers=PEERS)
    path = tmp_path / "research" / "AAA" / "report.json"
    old = json.loads(path.read_text())
    old["rating"]["methods"][0] |= {"name": "Its own history", "detail": "P/S moves from 3x"}
    path.write_text(json.dumps(old))
    assert desk.read("AAA")["rating"]["methods"][0]["name"] == "Its usual 5-year P/S"


def test_analyst_data_of_peers_is_kept_for_days(desk: ResearchDesk) -> None:
    street = FakeStreet()
    for _ in range(2):
        desk.refresh("AAA", replace(sources(), street=street), peers=["CCC"])
    assert street.asked == ["AAA", "CCC", "AAA"]


def test_reports_from_before_the_rating_still_open(desk: ResearchDesk, tmp_path: Path) -> None:
    desk.refresh("AAA", sources())
    path = tmp_path / "research" / "AAA" / "report.json"
    old = json.loads(path.read_text())
    del old["rating"], old["street"]
    path.write_text(json.dumps(old | {"sentiment": {"tone": {}}}))
    report = desk.read("AAA")
    assert (report["rating"], report["street"], report["sentiment"]) == (None, None, None)


def test_the_old_cash_flow_model_is_not_shown(desk: ResearchDesk, tmp_path: Path) -> None:
    desk.refresh("AAA", sources())
    folder = tmp_path / "research" / "AAA"
    old = json.loads((folder / "report.json").read_text())
    own = dict(old["valuation"]["assumptions"])
    for name in ("first_growth", "second_growth", "exit_multiple"):
        del own[name]
    (folder / "report.json").write_text(json.dumps(old | {"schema": 3}))
    (folder / "notes.json").write_text(json.dumps({"assumptions": own}))
    report = desk.read("AAA")
    assert "Refresh" in report["valuation"]["reason"]
    with pytest.raises(DataError, match="no cash flow model"):
        desk.value("AAA", own)
    # The user's own case is kept, and works with the new model.
    desk.refresh("AAA", sources())
    kept = desk.read("AAA")["notes"]["assumptions"]
    assert kept["first_growth"] == kept["growth"] == own["growth"]
    assert desk.value("AAA", kept)["result"]["per_share"] > 0


def test_banks_get_no_cash_flow_model(desk: ResearchDesk) -> None:
    desk.refresh("BANK", sources(), peers=["AAA", "BBB", "CCC"])
    report = desk.read("BANK")
    assert "banks" in report["valuation"]["reason"]
    assert [row["multiple"] for row in report["comps"]["implied"]] == ["P/E", "P/B"]
    with pytest.raises(DataError, match="no cash flow model"):
        desk.value("BANK", {})


@pytest.mark.parametrize(
    ("ticker", "problem"), [("FORE", "10-K"), ("FUND", "financial statements"), ("DDD", "Yahoo")]
)
def test_companies_that_cannot_be_covered(desk: ResearchDesk, ticker: str, problem: str) -> None:
    with pytest.raises(DataError, match=problem):
        desk.refresh(ticker, sources())
    assert not desk.exists(ticker)


def test_cancelling(desk: ResearchDesk) -> None:
    chosen = sources()
    chosen.cancel.set()
    with pytest.raises(CancelledError):
        desk.refresh("AAA", chosen)


def test_industries_come_from_us_filers_only(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "sub.txt",
            "cik\tname\tsic\tform\n1\tONE\t3571\t10-K\n1\tONE\t3571\t8-K\n6\tFORE\t3571\t20-F\n",
        )

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url.endswith("data-sets"):
            return httpx2.Response(200, text='<a href="/f/2025q2.zip"> <a href="/f/2025q1.zip">')
        if url.endswith(".zip"):
            first, last = map(int, request.headers["Range"][6:].split("-"))
            content = buffer.getvalue()
            headers = {"Content-Range": f"bytes {first}-{last}/{len(content)}"}
            return httpx2.Response(206, content=content[first : last + 1], headers=headers)
        if "/Revenues/" in url:
            value = 90 if "CY2024" in url else 70
            return httpx2.Response(200, json={"data": [{"cik": 1, "val": value}]})
        return sec(request) if "tickers" in url else httpx2.Response(404)

    cache = Cache(tmp_path)
    update_industries(cache, edgar(handler), date(2025, 9, 1))
    (row,) = cache.read_frame(INDUSTRIES).to_dict("records")
    assert (row["ticker"], row["sic"], row["revenue"]) == ("AAA", 3571, 90)


# The API


@pytest.fixture
def api(
    desk: ResearchDesk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(companies, "YahooPrices", FakePrices)
    monkeypatch.setattr(companies, "YahooStreet", FakeStreet)
    monkeypatch.setattr("tearsheet.desk.update_treasury", lambda _: None)
    Cache(tmp_path).write_frame(MENTIONS, pd.DataFrame({"ticker": ["X"]}))
    monkeypatch.setattr(
        companies, "EdgarClient", lambda agent: edgar(sec) if agent else EdgarClient(None)
    )
    app = create_app()
    settings = Settings(
        storage_dir=tmp_path, strategies_dir=tmp_path, scheduler=False, sec_user_agent="Test a@b.co"
    )
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app, base_url="http://localhost", headers={"X-Tearsheet": "1"}) as client:
        yield client


def test_api_round_trip(api: TestClient) -> None:
    assert api.get("/api/companies/search?q=maker of a").json()[0]["ticker"] == "AAA"
    job = finish(api, api.post("/api/companies", json={"ticker": "maker of aaa"}))
    assert job["result"] == {"ticker": "AAA"}, job["error"]
    assert [row["ticker"] for row in api.get("/api/companies").json()] == ["AAA"]
    report = api.get("/api/companies/AAA").json()

    base = report["valuation"]["assumptions"]
    url = "/api/companies/AAA/valuation"
    same = api.post(url, json=base).json()
    assert same["result"] == report["valuation"]["result"]
    richer = api.post(url, json=base | {"margin": 0.3}).json()
    assert richer["result"]["per_share"] > same["result"]["per_share"]
    refused = api.post(url, json=base | {"wacc": 0.01})
    assert (refused.status_code, "discount rate" in refused.json()["detail"]) == (400, True)

    file = api.get("/api/companies/AAA/workbook")
    assert "AAA-tearsheet-" in file.headers["content-disposition"]
    assert file.content.startswith(b"PK")  # A zip archive, as .xlsx files are.

    notes = {"thesis": "T", "catalysts": "C", "risks": "R", "assumptions": base}
    assert api.put("/api/companies/AAA/notes", json=notes).json()["updated"]
    assert api.get("/api/companies/AAA").json()["notes"]["thesis"] == "T"

    assert api.delete("/api/companies/AAA").status_code == 204
    assert api.get("/api/companies/AAA").status_code == 404


def test_api_refuses_bad_input(api: TestClient) -> None:
    assert api.post("/api/companies", json={"ticker": "../x"}).status_code == 400
    assert api.get("/api/companies/..%2Fx").status_code == 404
    assert api.get("/api/companies/a$b").status_code == 404
