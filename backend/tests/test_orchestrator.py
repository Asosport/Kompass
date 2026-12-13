from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from app import orchestrator
from app.agents import clarifier, matcher
from app.models import AgentEvent, ClarificationItem, TranscriptDelta

SAMPLE = "The client wants a revenue dashboard but success metrics are still vague. " * 8


def _collect(stream: AsyncIterator[AgentEvent]) -> list[AgentEvent]:
    async def run() -> list[AgentEvent]:
        return [e async for e in stream]

    return asyncio.run(run())


def _item(q: str) -> ClarificationItem:
    return ClarificationItem(priority="medium", question=q, rationale="Covers the dedup path in tests.")


def test_pasted_transcript_runs_full_pipeline() -> None:
    events = _collect(orchestrator.stream_run("m1", SAMPLE))
    kinds = [e.event for e in events]
    expected = {"clarification", "synthesis", "draft_email", "draft_brief", "plan", "assignments", "status"}
    assert expected <= set(kinds)
    assert kinds[-1] == "done"
    assert kinds.index("synthesis") < kinds.index("plan") < kinds.index("assignments") < kinds.index("status")


def test_empty_transcript_skips_drafts_but_finishes() -> None:
    events = _collect(orchestrator.stream_run("m-empty", ""))
    kinds = {e.event for e in events}
    assert "plan" not in kinds
    assert events[-1].event == "done"


def test_streaming_rounds_dedup_and_see_asked_questions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(orchestrator, "CLARIFY_WORD_THRESHOLD", 5)
    monkeypatch.setattr(orchestrator, "CLARIFY_DEBOUNCE_SECONDS", 9999.0)
    contexts: list[dict] = []

    async def fake_clarifier(ctx: dict) -> list[ClarificationItem]:
        contexts.append(ctx)
        n = len(contexts)
        return [
            _item("What is the exact success metric for the dashboard?"),
            _item(f"Which stakeholder owns the data feed number {n} for finance?"),
        ]

    monkeypatch.setattr(clarifier, "run", fake_clarifier)

    async def deltas() -> AsyncIterator[TranscriptDelta]:
        for chunk in [
            "Client wants the dashboard live by Friday",
            "Budget questions remain open for now",
            "Stakeholder list is still missing today",
        ]:
            yield TranscriptDelta(text=chunk, source="client")
            await asyncio.sleep(0.01)  # let the background round finish

    events = _collect(orchestrator.stream_run("m2", deltas()))
    questions = [e.message for e in events if e.event == "clarification"]

    assert len(contexts) >= 2
    assert len(questions) == len(set(questions))
    assert sum("success metric" in q for q in questions) == 1
    assert "What is the exact success metric for the dashboard?" in contexts[-1]["asked_questions"]


def test_slow_clarifier_does_not_block_transcript(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(orchestrator, "CLARIFY_WORD_THRESHOLD", 1)
    consumed: list[int] = []
    release = asyncio.Event()
    calls = 0

    async def slow_clarifier(_: dict) -> list[ClarificationItem]:
        nonlocal calls
        calls += 1
        if calls == 1:
            await release.wait()
        return []

    monkeypatch.setattr(clarifier, "run", slow_clarifier)

    async def deltas() -> AsyncIterator[TranscriptDelta]:
        for i in range(20):
            consumed.append(i)
            yield TranscriptDelta(text=f"word number {i}", source="consultant")
            await asyncio.sleep(0)
        # Every delta was pulled while the first round was still blocked.
        assert len(consumed) == 20
        release.set()

    events = _collect(orchestrator.stream_run("m3", deltas()))
    assert events[-1].event == "done"
    assert calls >= 2  # the blocked round plus a final round over the unseen text


def test_agent_crash_emits_error_event(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*_: object, **__: object) -> dict:
        raise RuntimeError("matcher exploded")

    monkeypatch.setattr(matcher, "run", boom)
    events = _collect(orchestrator.stream_run("m4", SAMPLE))
    assert events[-1].event == "error"
    assert "plan" in {e.event for e in events}
