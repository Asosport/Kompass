"""SQLite persistence for meetings, their event history, and documents.

Every event a run emits is stored, so a meeting can be reopened after a
page reload or a server restart and rebuilt by replaying its events (the
frontend reuses the same reducer it uses for live events). Audio frame
counters are not stored: they are noise once the meeting is over.

sqlite3 is synchronous; calls are short and run in a worker thread so they
never block the event loop. One connection per call keeps it thread-safe.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.models import AgentEvent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL DEFAULT '',
    mode        TEXT NOT NULL,              -- 'live' | 'transcript'
    status      TEXT NOT NULL,              -- 'running' | 'done' | 'error' | 'interrupted'
    team_json   TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    meeting_id  TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    seq         INTEGER NOT NULL,
    event       TEXT NOT NULL,
    source      TEXT NOT NULL,
    message     TEXT NOT NULL,
    timestamp   TEXT NOT NULL,
    data_json   TEXT,
    PRIMARY KEY (meeting_id, seq)
);
CREATE TABLE IF NOT EXISTS documents (
    meeting_id  TEXT NOT NULL,
    filename    TEXT NOT NULL,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_meeting ON documents(meeting_id);
CREATE INDEX IF NOT EXISTS meetings_created ON meetings(created_at DESC);
"""

# Terminal event names and the meeting status they map to.
_TERMINAL = {"done": "done", "error": "error"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


_schema_ready: set[Path] = set()


def _db_path() -> Path:
    path = Path(get_settings().database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path not in _schema_ready:
        conn.executescript(_SCHEMA)
        _schema_ready.add(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create tables and mark runs that died with the previous process."""
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            "UPDATE meetings SET status = 'interrupted', updated_at = ? WHERE status = 'running'",
            (_now(),),
        )


# --- meetings ---------------------------------------------------------------


def _create_meeting(meeting_id: str, mode: str, team: list[dict]) -> None:
    now = _now()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO meetings (id, mode, status, team_json, created_at, updated_at) "
            "VALUES (?, ?, 'running', ?, ?, ?)",
            (meeting_id, mode, json.dumps(team), now, now),
        )


def _get_meeting(meeting_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
    if row is None:
        return None
    meeting = dict(row)
    meeting["team"] = json.loads(meeting.pop("team_json"))
    return meeting


def _list_meetings(limit: int) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, title, mode, status, created_at, updated_at FROM meetings "
            "ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def _delete_meeting(meeting_id: str) -> bool:
    with _connect() as conn:
        conn.execute("DELETE FROM documents WHERE meeting_id = ?", (meeting_id,))
        cur = conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
        return cur.rowcount > 0


# --- events -----------------------------------------------------------------


def _append_event(meeting_id: str, seq: int, event: AgentEvent) -> None:
    now = _now()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO events (meeting_id, seq, event, source, message, timestamp, data_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                meeting_id,
                seq,
                event.event,
                event.source,
                event.message,
                event.timestamp.isoformat(),
                json.dumps(event.data) if event.data is not None else None,
            ),
        )
        if event.event in _TERMINAL:
            conn.execute(
                "UPDATE meetings SET status = ?, updated_at = ? WHERE id = ?",
                (_TERMINAL[event.event], now, meeting_id),
            )
        elif event.event == "synthesis" and event.data:
            title = str(event.data.get("project_summary", "")).strip()
            title = (title[:77] + "…") if len(title) > 80 else title
            conn.execute(
                "UPDATE meetings SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, meeting_id),
            )
        else:
            conn.execute("UPDATE meetings SET updated_at = ? WHERE id = ?", (now, meeting_id))


def _set_status(meeting_id: str, status: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE meetings SET status = ?, updated_at = ? WHERE id = ? AND status = 'running'",
            (status, _now(), meeting_id),
        )


def _events(meeting_id: str) -> list[AgentEvent]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT event, source, message, timestamp, data_json FROM events "
            "WHERE meeting_id = ? ORDER BY seq",
            (meeting_id,),
        ).fetchall()
    return [
        AgentEvent(
            event=r["event"],
            source=r["source"],
            message=r["message"],
            timestamp=datetime.fromisoformat(r["timestamp"]),
            data=json.loads(r["data_json"]) if r["data_json"] else None,
        )
        for r in rows
    ]


# --- documents --------------------------------------------------------------


def _add_document(meeting_id: str, filename: str, text: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO documents (meeting_id, filename, text, created_at) VALUES (?, ?, ?, ?)",
            (meeting_id, filename, text, _now()),
        )


def _documents(meeting_id: str) -> list[dict[str, str]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT filename, text FROM documents WHERE meeting_id = ? ORDER BY rowid",
            (meeting_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# --- async API ----------------------------------------------------------------


async def create_meeting(meeting_id: str, mode: str, team: list[dict]) -> None:
    await asyncio.to_thread(_create_meeting, meeting_id, mode, team)


async def get_meeting(meeting_id: str) -> dict[str, Any] | None:
    return await asyncio.to_thread(_get_meeting, meeting_id)


async def list_meetings(limit: int = 100) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_list_meetings, limit)


async def delete_meeting(meeting_id: str) -> bool:
    return await asyncio.to_thread(_delete_meeting, meeting_id)


async def append_event(meeting_id: str, seq: int, event: AgentEvent) -> None:
    await asyncio.to_thread(_append_event, meeting_id, seq, event)


async def set_status(meeting_id: str, status: str) -> None:
    await asyncio.to_thread(_set_status, meeting_id, status)


async def events(meeting_id: str) -> list[AgentEvent]:
    return await asyncio.to_thread(_events, meeting_id)


async def add_document(meeting_id: str, filename: str, text: str) -> None:
    await asyncio.to_thread(_add_document, meeting_id, filename, text)


async def documents(meeting_id: str) -> list[dict[str, str]]:
    return await asyncio.to_thread(_documents, meeting_id)


async def document_text(meeting_id: str) -> str | None:
    docs = await documents(meeting_id)
    if not docs:
        return None
    return "\n\n".join(f"[{d['filename']}]\n{d['text']}" for d in docs)
