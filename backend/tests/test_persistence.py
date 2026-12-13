"""Persistence, replay, run lifecycle and access control."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import store
from app.config import get_settings
from app.main import app
from app.routes import audio_ws

TRANSCRIPT = "The client wants a revenue dashboard by June with clear KPIs. Ana owns design. " * 6


def _events(sse_text: str) -> list[str]:
    return [line[len("event: ") :] for line in sse_text.splitlines() if line.startswith("event: ")]


def _run_paste(client: TestClient, meeting_id: str) -> str:
    with client.stream("POST", f"/api/meetings/{meeting_id}/stream", json={"transcript": TRANSCRIPT}) as res:
        assert res.status_code == 200
        return "".join(res.iter_text())


def test_finished_meeting_is_listed_and_replays_identically() -> None:
    client = TestClient(app)
    live = _run_paste(client, "persist-1")
    assert _events(live)[0] == "transcript"  # the pasted text is part of the record

    listing = client.get("/api/meetings").json()
    row = next(m for m in listing if m["id"] == "persist-1")
    assert row["status"] == "done"
    assert row["mode"] == "transcript"

    replay = client.get("/api/meetings/persist-1/stream")
    assert replay.status_code == 200
    assert _events(replay.text) == _events(live)


def test_reusing_an_id_is_409_and_unknown_id_is_404() -> None:
    client = TestClient(app)
    _run_paste(client, "persist-2")
    again = client.post("/api/meetings/persist-2/stream", json={"transcript": TRANSCRIPT})
    assert again.status_code == 409
    assert client.get("/api/meetings/never-ran/stream").status_code == 404
    assert client.get("/api/meetings/never-ran").status_code == 404


def test_empty_paste_is_422() -> None:
    client = TestClient(app)
    res = client.post("/api/meetings/persist-3/stream", json={"transcript": "   "})
    assert res.status_code == 422


def test_delete_removes_meeting_events_and_documents() -> None:
    client = TestClient(app)
    brief = {"file": ("brief.txt", b"Scope is the dashboard.")}
    client.post("/api/meetings/persist-4/documents", files=brief)
    _run_paste(client, "persist-4")
    assert client.get("/api/meetings/persist-4/documents").json()
    assert client.delete("/api/meetings/persist-4").status_code == 200
    assert client.get("/api/meetings/persist-4").status_code == 404
    assert client.get("/api/meetings/persist-4/documents").json() == []
    assert client.delete("/api/meetings/persist-4").status_code == 404


def test_deleted_meeting_is_gone_even_while_its_run_is_cached() -> None:
    with TestClient(app) as client:  # keeps the finished run in memory
        _run_paste(client, "persist-10")
        assert client.delete("/api/meetings/persist-10").status_code == 200
        assert client.get("/api/meetings/persist-10/stream").status_code == 404
        assert (
            client.post("/api/meetings/persist-10/stream", json={"transcript": TRANSCRIPT}).status_code == 200
        )


def test_documents_uploaded_before_the_run_reach_it() -> None:
    client = TestClient(app)
    client.post(
        "/api/meetings/persist-5/documents",
        files={"file": ("brief.txt", b"Budget is capped at forty thousand euros.")},
    )
    docs = client.get("/api/meetings/persist-5/documents").json()
    assert docs == [{"filename": "brief.txt", "chars": len("Budget is capped at forty thousand euros.")}]

    async def check() -> str | None:
        return await store.document_text("persist-5")

    assert "forty thousand" in (asyncio.run(check()) or "")


def test_run_survives_client_disconnect_and_can_be_reattached() -> None:
    with TestClient(app) as client:  # one event loop for the whole test, like a real server
        with client.stream("POST", "/api/meetings/persist-6/stream", json={"transcript": TRANSCRIPT}) as res:
            assert res.status_code == 200
            next(res.iter_lines())  # read a little, then hang up
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            meeting = client.get("/api/meetings/persist-6").json()
            if meeting["status"] != "running":
                break
            time.sleep(0.1)
        assert meeting["status"] == "done"
        replay = client.get("/api/meetings/persist-6/stream").text
        assert "event: plan" in replay and "event: done" in replay


def test_restart_marks_running_meetings_interrupted() -> None:
    async def scenario() -> dict:
        await store.create_meeting("persist-7", "live", [])
        await asyncio.to_thread(store.init_db)  # what the next process does on startup
        meeting = await store.get_meeting("persist-7")
        assert meeting is not None
        return meeting

    assert asyncio.run(scenario())["status"] == "interrupted"


def test_title_comes_from_the_synthesis() -> None:
    client = TestClient(app)
    _run_paste(client, "persist-8")
    title = client.get("/api/meetings/persist-8").json()["title"]
    assert title and len(title) <= 80


def test_live_stop_and_inject_need_a_live_run() -> None:
    client = TestClient(app)
    assert client.post("/api/meetings/nobody/live/stop").status_code == 404
    assert client.post("/api/meetings/nobody/live/inject-demo").status_code == 409


# --- auth -------------------------------------------------------------------


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(get_settings(), "api_token", "s3cret-token")
    return "s3cret-token"


def test_api_needs_token_when_configured(token: str) -> None:
    client = TestClient(app)
    assert client.get("/api/meetings").status_code == 401
    assert client.get("/api/meetings", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/meetings", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    health = client.get("/health").json()  # stays open for probes
    assert health["auth_required"] is True


def test_cors_preflight_passes_without_token(token: str) -> None:
    client = TestClient(app)
    res = client.options(
        "/api/meetings",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert res.status_code == 200


def test_401_still_carries_cors_headers(token: str) -> None:
    client = TestClient(app)
    res = client.get("/api/meetings", headers={"Origin": "http://localhost:5173"})
    assert res.status_code == 401
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_websocket_rejects_missing_token(token: str) -> None:
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect("/ws/audio/ws-1"):
        pass
    assert exc.value.code == 4401


def test_websocket_without_live_run_is_4404(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_run(meeting_id: str, wait_seconds: float = 5.0) -> None:
        return None

    monkeypatch.setattr(audio_ws, "wait_for_run", no_run)
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect("/ws/audio/ws-2"):
        pass
    assert exc.value.code == 4404


def test_event_data_round_trips_through_sqlite() -> None:
    client = TestClient(app)
    live = _run_paste(client, "persist-9")
    replay = client.get("/api/meetings/persist-9/stream").text

    def plan_payload(text: str) -> dict:
        lines = text.splitlines()
        i = lines.index("event: plan")
        return json.loads(lines[i + 1][len("data: ") :])

    assert plan_payload(live) == plan_payload(replay)
