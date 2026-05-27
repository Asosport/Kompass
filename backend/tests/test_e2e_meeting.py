from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app import llm, orchestrator
from app.agents import clarifier
from app.models import AgentEvent


def _collect(stream: AsyncIterator[AgentEvent]) -> list[AgentEvent]:
    async def _run() -> list[AgentEvent]:
        return [event async for event in stream]

    return asyncio.run(_run())


def test_sample_transcript_emits_full_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    monkeypatch.setattr(clarifier, "_FALLBACK_WARNING_EMITTED", True)

    sample_path = Path(__file__).resolve().parents[2] / "data" / "sample_meetings" / "kickoff_transcript.txt"
    transcript = sample_path.read_text(encoding="utf-8")

    events = _collect(
        orchestrator.stream_run(meeting_id="kickoff-001", transcript_source=transcript)
    )

    event_types = {e.event for e in events}
    assert "clarification" in event_types
    assert "synthesis" in event_types
    assert "draft_email" in event_types
    assert "plan" in event_types
    assert "status" in event_types
    assert "done" in event_types

    clarification = next(e for e in events if e.event == "clarification")
    assert clarification.data is not None
    assert "question" in clarification.data
