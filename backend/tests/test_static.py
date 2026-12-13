"""Serving the built frontend from the API process."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Kompass</title>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("nope")
    monkeypatch.setattr(get_settings(), "static_dir", str(tmp_path))
    import app.main

    module = importlib.reload(app.main)
    yield TestClient(module.app)
    monkeypatch.setattr(get_settings(), "static_dir", None)
    importlib.reload(app.main)


def test_serves_index_and_assets(client: TestClient) -> None:
    assert "Kompass" in client.get("/").text
    asset = client.get("/assets/app.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]


def test_client_routes_fall_back_to_index(client: TestClient) -> None:
    res = client.get("/history")
    assert res.status_code == 200 and "Kompass" in res.text


def test_api_routes_are_not_shadowed(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/meetings").status_code == 200
    assert client.get("/api/does-not-exist").status_code == 404


def test_no_path_traversal(client: TestClient) -> None:
    res = client.get("/..%2Fsecret.txt")
    assert "nope" not in res.text
