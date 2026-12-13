from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_paste_stream_returns_sse_events() -> None:
    body = {"transcript": "The client wants a dashboard with vague metrics. " * 8}
    with client.stream("POST", "/api/meetings/demo-1/stream", json=body) as res:
        assert res.status_code == 200
        text = "".join(res.iter_text())
    assert "event: plan" in text
    assert "event: done" in text


def test_rejects_bad_meeting_id() -> None:
    res = client.post("/api/meetings/bad%20id!/stream", json={"transcript": "x"})
    assert res.status_code == 422


def test_document_upload_and_type_check() -> None:
    ok = client.post(
        "/api/meetings/demo-2/documents", files={"file": ("brief.txt", b"Scope is the revenue dashboard.")}
    )
    assert ok.status_code == 200 and ok.json()["chars_ingested"] > 0
    bad = client.post("/api/meetings/demo-2/documents", files={"file": ("deck.pptx", b"\x00\x01")})
    assert bad.status_code == 415


def test_stop_without_live_session_is_404() -> None:
    assert client.post("/api/meetings/nobody-here/live/stop").status_code == 404
