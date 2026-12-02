from pathlib import Path

from fastapi.testclient import TestClient

from tearsheet import __version__
from tearsheet.api.app import create_app
from tearsheet.config import Settings, get_settings


def client_with_storage(storage_dir: Path) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(storage_dir=storage_dir)
    return TestClient(app, base_url="http://localhost")


def test_health_ok_when_storage_is_writable(tmp_path: Path) -> None:
    response = client_with_storage(tmp_path).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "storage_writable": True,
    }


def test_health_degraded_when_storage_is_missing(tmp_path: Path) -> None:
    response = client_with_storage(tmp_path / "missing").get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["storage_writable"] is False
