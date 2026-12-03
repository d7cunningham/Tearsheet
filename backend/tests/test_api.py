"""The API behind the editor: files, runs, downloads and keeping other websites out."""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tearsheet.api.app import create_app
from tearsheet.config import Settings, get_settings
from tearsheet.data.cache import Cache
from tearsheet.data.errors import ProviderError
from tearsheet.data.update import Update
from tearsheet.data.yahoo import YahooPrices
from tearsheet.research_log import ResearchLog
from tests.test_cli import random_factors_file
from tests.test_prices import price_frame

SOURCE = """
from tearsheet.engine.strategy import Strategy

class Hold(Strategy):
    universe = ["AAA"]
    size = 1.0
    grid = {"size": [0.5, 1.0]}

    def on_bar(self, data, portfolio):
        print("hello")
        portfolio.set_weights({"AAA": self.size})
"""


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    prices = 100 * np.exp(np.random.default_rng(0).normal(0.0005, 0.01, 1300).cumsum())
    Cache(tmp_path / "storage").write_prices("AAA", price_frame(prices.tolist(), "2018-01-01"))
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        storage_dir=tmp_path / "storage", strategies_dir=tmp_path / "strategies", scheduler=False
    )
    headers = {"X-Tearsheet": "1"}
    with TestClient(app, base_url="http://localhost", headers=headers) as client:
        yield client


def finish(client: TestClient, response: Any) -> dict[str, Any]:  # noqa: ANN401
    """Wait for a job started by `response`."""
    assert response.status_code == 202, response.text
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(f"/api/runs/{response.json()['id']}").json()
        if job["state"] not in ("queued", "running"):
            return job
        time.sleep(0.02)
    raise AssertionError("The job never finished")


def run(client: TestClient, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    body = {"kind": "backtest", "source": SOURCE, "benchmark": "AAA"} | changes
    return finish(client, client.post("/api/runs", json=body))


# Other websites


def test_other_sites_cannot_run_code(client: TestClient) -> None:
    body = {"kind": "backtest", "source": SOURCE}
    without = TestClient(client.app, base_url="http://localhost")
    assert without.post("/api/runs", json=body).status_code == 403
    assert without.put("/api/strategies/a", json={"source": ""}).status_code == 403
    rebound = client.post("/api/runs", json=body, headers={"Host": "evil.example"})
    assert rebound.status_code == 403
    assert client.get("/api/strategies", headers={"Host": "evil.example"}).status_code == 403
    # A page may only send the header if this says so, and it never does.
    preflight = client.options("/api/runs", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in preflight.headers


# Files


def test_files_round_trip_and_refuse_to_overwrite_changes(
    client: TestClient, tmp_path: Path
) -> None:
    url = "/api/strategies/my_idea"
    source = '"""First line\nof docs.\n\nMore."""\n# café\n'
    created = client.put(url, json={"source": source}).json()
    assert (tmp_path / "strategies" / "my_idea.py").read_text(encoding="utf-8") == source
    assert client.get(url).json() == created
    assert client.get("/api/strategies").json()[0]["summary"] == "First line of docs."

    assert client.put(url, json={"source": "x"}).status_code == 409  # Creating it again.
    (tmp_path / "strategies" / "my_idea.py").write_text("edited elsewhere", encoding="utf-8")
    stale = {"source": "x", "based_on": created["version"]}
    assert client.put(url, json=stale).status_code == 409
    assert client.get(url).json()["source"] == "edited elsewhere"
    fresh = stale | {"based_on": client.get(url).json()["version"]}
    assert client.put(url, json=fresh).status_code == 200


@pytest.mark.parametrize("name", ["..%2Fescape", "Upper", "1st", "a.b", "a" * 49])
def test_bad_file_names(client: TestClient, tmp_path: Path, name: str) -> None:
    assert client.put(f"/api/strategies/{name}", json={"source": "x"}).status_code in (400, 404)
    assert client.get(f"/api/strategies/{name}").status_code == 404
    assert not list(tmp_path.glob("**/*.py"))


def test_deleting_a_strategy_needs_its_current_version(client: TestClient, tmp_path: Path) -> None:
    url = "/api/strategies/idea"
    path = tmp_path / "strategies" / "idea.py"
    client.put(url, json={"source": "old"})
    (listed,) = client.get("/api/strategies").json()
    path.write_text("edited elsewhere", encoding="utf-8")
    assert client.delete(url, params={"version": listed["version"]}).status_code == 409
    assert path.exists()
    (listed,) = client.get("/api/strategies").json()
    assert client.delete(url, params={"version": listed["version"]}).status_code == 204
    assert not path.exists()
    assert client.delete(url, params={"version": listed["version"]}).status_code == 404


# Runs


def test_backtest(client: TestClient) -> None:
    job = run(client, settings={"initial_cash": 5000, "costs": {"spread_bps": 10}})
    assert job["state"] == "done", job
    assert "hello" in job["result"]["logs"]
    report = client.get(f"/api/reports/{job['result']['report_id']}").json()
    assert report["settings"]["initial_cash"] == 5000
    assert report["settings"]["costs"]["spread_bps"] == 10
    assert report["metrics"]["total_return"] == job["result"]["summary"]["total_return"]


def test_validation_then_holdout(client: TestClient) -> None:
    job = run(client, kind="validation", train_months=12)
    assert job["state"] == "done", job
    validation = client.get(f"/api/validations/{job['result']['validation_id']}").json()
    assert validation["walk_forward"]["folds"]
    assert client.get("/api/results").json()[0]["versions"] == 2
    assert client.get("/api/holdout").json() == {"start": "2025-01-01", "uses": []}

    # The page sends back exactly what was validated. These prices end before the holdout.
    again = run(
        client, kind="holdout", source=validation["source"], settings=validation["settings"]
    )
    assert again["state"] == "failed"
    assert "enough price history" in again["error"]


def test_deleting_reports_keeps_the_count_of_versions_tried(
    client: TestClient, tmp_path: Path
) -> None:
    kept = run(client)["result"]["report_id"]
    for kind, key, folder in (
        ("backtest", "report_id", "reports"),
        ("validation", "validation_id", "validations"),
    ):
        url = f"/api/{folder}/{run(client, kind=kind, train_months=12)['result'][key]}"
        assert client.delete(url).status_code == 204
        assert client.get(url).status_code == 404
        assert client.delete(url).status_code == 404
    assert [row["id"] for row in client.get("/api/results").json()] == [kept]
    assert [p.name for p in (tmp_path / "storage" / "reports").iterdir()] == [kept]
    assert len(ResearchLog(tmp_path / "storage").trials("Hold")) == 2


@pytest.mark.parametrize("bad", ["..", "%2E%2E", "..%2Fprices", "."])
def test_delete_only_touches_reports(client: TestClient, tmp_path: Path, bad: str) -> None:
    assert client.delete(f"/api/reports/{bad}").status_code in (404, 405)
    assert (tmp_path / "storage" / "prices" / "AAA.parquet").exists()


def test_errors_point_at_the_line(client: TestClient) -> None:
    job = run(client, source=SOURCE.replace('print("hello")', "oops"))
    assert job["state"] == "failed"
    assert "NameError" in job["error"]
    assert job["error_line"] == 10
    assert run(client, source="def broken(:")["error_line"] == 1


def test_missing_data_is_listed_for_download(client: TestClient) -> None:
    job = run(client, source=SOURCE.replace('["AAA"]', '["AAA", "NEW", "brk.b"]'))
    assert job["missing_tickers"] == ["NEW", "BRK-B"]


@pytest.mark.parametrize(
    "bad",
    [
        {"settings": {"initial_cash": -1}},
        {"settings": {"costs": {"spread_bps": -1}}},
        {"benchmark": "../x"},
    ],
)
def test_bad_settings(client: TestClient, bad: dict[str, Any]) -> None:
    body = {"kind": "backtest", "source": SOURCE} | bad
    assert client.post("/api/runs", json=body).status_code == 400


def test_cancelling_stops_the_strategy(client: TestClient) -> None:
    slow = SOURCE.replace('print("hello")', "import time; time.sleep(60)")
    response = client.post("/api/runs", json={"kind": "backtest", "source": slow})
    began = time.monotonic()
    while client.get(f"/api/runs/{response.json()['id']}").json()["state"] == "queued":
        time.sleep(0.02)
    client.delete(f"/api/runs/{response.json()['id']}")
    assert finish(client, response)["state"] == "cancelled"
    assert time.monotonic() - began < 20
    assert client.get("/api/runs/unknown").status_code == 404


def test_an_internal_error_doesnt_leak_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("tearsheet.api.runs.run_backtest", fail)
    job = run(client)
    assert job["state"] == "failed"
    assert "secret" not in job["error"]


# Downloads


def test_download(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(_: YahooPrices, ticker: str) -> Any:  # noqa: ANN401
        if ticker == "BAD":
            raise ProviderError("BAD: Yahoo has no prices for this ticker")
        return price_frame([1, 2, 3])

    monkeypatch.setattr(YahooPrices, "fetch", fetch)
    monkeypatch.setattr("tearsheet.data.update.fetch_factors", random_factors_file)
    job = finish(client, client.post("/api/data", json={"tickers": ["new", "bad", "NEW"]}))
    assert [(u["ticker"], u["ok"]) for u in job["result"]["updates"]] == [
        ("NEW", True),
        ("BAD", False),
        ("-", True),
    ]
    listed = client.get("/api/data").json()
    assert [row["ticker"] for row in listed["tickers"]] == ["AAA", "NEW"]
    assert listed["tickers"][1]["days"] == 3
    assert client.post("/api/data", json={"tickers": ["../x"]}).status_code == 400


# Forward tests and portfolios


def test_forward_test_lifecycle(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    days = pd.bdate_range("2018-01-01", pd.Timestamp.now().normalize())
    recent = price_frame((100 + np.arange(len(days)) * 0.1).tolist(), "2018-01-01")
    monkeypatch.setattr(YahooPrices, "fetch", lambda *_: recent)
    for module in ("api.runs", "daily"):
        monkeypatch.setattr(
            f"tearsheet.{module}.update_factors", lambda _: Update("-", "factors", True, "")
        )
    report_id = run(client)["result"]["report_id"]
    body = {"kind": "backtest", "report_id": report_id}
    job = finish(client, client.post("/api/forward", json=body))
    assert job["state"] == "done", job
    url = f"/api/forward/{job['result']['forward_id']}"
    view = client.get(url).json()
    assert (view["name"], view["status"], view["days"]) == ("Hold", "running", 1)
    assert view["waiting"] == {"AAA": "move to 100.0% of the account"}

    again = finish(client, client.post("/api/forward", json=body))
    assert "already" in again["error"]
    assert finish(client, client.post("/api/forward/update"))["state"] == "done"
    assert client.post(f"{url}/stop").json()["status"] == "stopped"
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    listed = client.get("/api/forward").json()
    assert (listed["tests"], len(listed["deleted"])) == ([], 1)
    missing = client.post("/api/forward", json=body | {"report_id": "nope"})
    assert missing.status_code == 404


def test_portfolio_lifecycle(client: TestClient) -> None:
    assert client.post("/api/portfolios", json={"name": "x"}).status_code == 424  # No SPY yet.
    assert client.post("/api/portfolios", json={"name": " ", "benchmark": "AAA"}).status_code == 400
    created = client.post("/api/portfolios", json={"name": "Mine", "benchmark": "AAA"})
    url = f"/api/portfolios/{created.json()['id']}"
    trades = f"{url}/trades"
    assert client.post(trades, json={"ticker": "BBB", "shares": 1}).status_code == 424
    assert client.post(trades, json={"ticker": "AAA", "shares": -1}).status_code == 400
    view = client.post(trades, json={"ticker": "AAA", "shares": 5, "day": "2022-01-03"}).json()
    assert view["holdings"][0]["shares"] == 5
    assert view["report"]["benchmark"]["ticker"] == "AAA"
    assert client.get("/api/portfolios").json()[0]["positions"] == 1
    emptied = client.delete(f"{trades}/{view['trades'][0]['id']}").json()
    assert emptied["holdings"] == []
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
