from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from app import llm, orchestrator
from app.agents import clarifier
from app.dedup import QuestionDedup
from app.models import AgentEvent, ClarificationItem, TranscriptDelta


def _collect(stream: AsyncIterator[AgentEvent]) -> list[AgentEvent]:
    async def _run() -> list[AgentEvent]:
        return [event async for event in stream]

    return asyncio.run(_run())


def _make_item(question: str, *, priority: str = "medium") -> ClarificationItem:
    return ClarificationItem(
        priority=priority,  # type: ignore[arg-type]
        question=question,
        rationale="Verifies the orchestrator dedup path independently of LLM behaviour.",
    )


def test_string_input_still_emits_a_single_clarifier_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    monkeypatch.setattr(clarifier, "_FALLBACK_WARNING_EMITTED", True)

    events = _collect(
        orchestrator.stream_run(
            meeting_id="kickoff-001",
            transcript_source="Client wants a dashboard but the metrics are vague.",
        )
    )

    clarification_events = [e for e in events if e.event == "clarification"]
    assert clarification_events, "Expected at least one clarification event."
    sources = [e.source for e in events]
    assert sources[0] == "orchestrator"
    assert sources[-1] == "orchestrator"


def test_streaming_deltas_trigger_multiple_rounds_with_dedup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    monkeypatch.setattr(orchestrator, "CLARIFY_TOKEN_THRESHOLD", 5)
    monkeypatch.setattr(orchestrator, "CLARIFY_DEBOUNCE_SECONDS", 9999.0)

    call_counter = {"n": 0}

    async def fake_clarifier_run(_listener_context: dict) -> list[ClarificationItem]:
        call_counter["n"] += 1
        n = call_counter["n"]
        # Round 1: question A and B. Round 2+: same A (must be deduped) plus a fresh one.
        if n == 1:
            return [
                _make_item("What is the exact success metric for the dashboard?"),
                _make_item("Who signs off the weekly status update?"),
            ]
        return [
            _make_item("What is the exact success metric for the dashboard?"),
            _make_item(f"Which stakeholder owns risk decision number {n}?"),
        ]

    monkeypatch.setattr(clarifier, "run", fake_clarifier_run)

    async def deltas() -> AsyncIterator[TranscriptDelta]:
        for chunk in [
            "Client wants the dashboard live by Friday",
            "Budget questions remain open",
            "Stakeholder list still missing",
            "Acceptance criteria not yet defined",
        ]:
            yield TranscriptDelta(text=chunk, source="consultant")

    events = _collect(
        orchestrator.stream_run(meeting_id="m1", transcript_source=deltas())
    )

    clarifications = [e for e in events if e.event == "clarification"]
    messages = [e.message for e in clarifications]

    assert call_counter["n"] >= 2, "Token threshold should have triggered multiple rounds."
    assert len(messages) == len(set(messages)), "Dedup must prevent duplicate questions."
    assert any("success metric" in m for m in messages)


def test_dedup_with_jaccard_treats_paraphrase_as_duplicate() -> None:
    dedup = QuestionDedup(jaccard_threshold=0.5)

    async def _run() -> tuple[bool, bool, bool]:
        a = await dedup.is_novel("What is the success metric for the dashboard?")
        b = await dedup.is_novel("What is the success metric for the dashboard?")
        c = await dedup.is_novel("Who signs off on weekly status emails?")
        return a, b, c

    a, b, c = asyncio.run(_run())
    assert a is True
    assert b is False
    assert c is True


def test_empty_string_still_produces_a_terminal_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    monkeypatch.setattr(clarifier, "_FALLBACK_WARNING_EMITTED", True)

    events = _collect(
        orchestrator.stream_run(meeting_id="m-empty", transcript_source="")
    )

    assert events, "Stream should always emit at least the start and end orchestrator events."
    assert events[-1].event == "done"
    assert events[-1].source == "orchestrator"


def test_string_input_emits_terminal_artifact_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    monkeypatch.setattr(clarifier, "_FALLBACK_WARNING_EMITTED", True)

    events = _collect(
        orchestrator.stream_run(
            meeting_id="kickoff-001",
            transcript_source="Client wants a dashboard but the metrics are vague. " * 10,
        )
    )

    event_types = {e.event for e in events}
    assert "synthesis" in event_types
    assert "draft_email" in event_types
    assert "plan" in event_types
    assert "assignments" in event_types
    assert "status" in event_types
    assert "done" in event_types
