from fastapi.testclient import TestClient

from ehon.__main__ import DEFAULT_PORT, build_parser
from ehon.api.app import create_app


def test_health_returns_status_and_version() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0"}


def test_cors_allows_vite_dev_server() -> None:
    client = TestClient(create_app())
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_allows_packaged_desktop_app() -> None:
    client = TestClient(create_app())
    response = client.get("/health", headers={"Origin": "app://ehon"})
    assert response.headers["access-control-allow-origin"] == "app://ehon"


def test_cors_rejects_file_pages() -> None:
    client = TestClient(create_app())
    response = client.get("/health", headers={"Origin": "null"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_rejects_other_origins() -> None:
    client = TestClient(create_app())
    response = client.get("/health", headers={"Origin": "http://example.com"})
    assert "access-control-allow-origin" not in response.headers


def test_serve_default_port_is_8765() -> None:
    args = build_parser().parse_args(["serve"])
    assert args.port == DEFAULT_PORT == 8765
