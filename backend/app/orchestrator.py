"""Orchestrator coordinating the Kompass agent pipeline.

The hero feature is the streaming clarifier loop: as transcript flows in,
re-run the Clarifier on a debounced cadence and only yield novel
questions to the UI. The existing one-shot ``str`` input path is kept so
the current SSE GET endpoint and CI demo keep working unchanged.

Trigger thresholds for the re-clarify pass are tunable here:

- ``CLARIFY_DEBOUNCE_SECONDS`` — fire after this many seconds of new
  transcript even if the token budget hasn't filled.
- ``CLARIFY_TOKEN_THRESHOLD`` — fire after this many new whitespace
  tokens, whichever comes first.

The Week-20 synthesis chain (synthesizer → communicator → planner →
matcher → status) still runs once at end-of-stream so the existing demo
keeps emitting its terminal events. Wiring that into the streaming loop
is Lawer-heavy and lives in a follow-up PR.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from time import monotonic
from typing import Union

from app.agents import clarifier, communicator, listener, matcher, planner, status, synthesizer
from app.dedup import QuestionDedup
from app.models import AgentEvent, TranscriptDelta

CLARIFY_DEBOUNCE_SECONDS: float = 25.0
CLARIFY_TOKEN_THRESHOLD: int = 400


TranscriptSource = Union[str, AsyncIterator[TranscriptDelta]]


def _make_event(source: str, message: str, event: str = "update") -> AgentEvent:
    return AgentEvent(
        event=event,
        source=source,
        message=message,
        timestamp=datetime.utcnow(),
    )


async def _as_delta_stream(source: TranscriptSource) -> AsyncIterator[TranscriptDelta]:
    """Normalize either input shape into an async iterator of deltas.

    String input becomes a single-delta stream so the current GET endpoint
    flows through the same loop as the WebSocket-driven path.
    """
    if isinstance(source, str):
        yield TranscriptDelta(text=source or "(empty transcript)", source="unknown")
        return
    async for delta in source:
        yield delta


def _approx_tokens(text: str) -> int:
    """Cheap whitespace-token count.

    Real token counts vary 1.2–1.4× this on English text. The threshold
    constants account for that — keep this lightweight rather than
    importing tiktoken for one rough check.
    """
    return len(text.split())


async def _run_clarifier_round(
    transcript_buffer: str,
    dedup: QuestionDedup,
) -> AsyncIterator[AgentEvent]:
    """Run Listener → Clarifier once and yield only novel question events."""
    listener_context = await listener.run(transcript_buffer)
    yield _make_event("listener", "Listener summarised rolling transcript.")

    items = await clarifier.run(listener_context)
    emitted = 0
    for item in items:
        if not await dedup.is_novel(item.question):
            continue
        yield AgentEvent(
            event="clarification",
            source="clarifier",
            message=item.question,
            timestamp=datetime.utcnow(),
        )
        emitted += 1
    yield _make_event(
        "clarifier",
        f"Clarifier round emitted {emitted} new questions ({len(items) - emitted} deduped).",
    )


async def stream_run(
    meeting_id: str,
    transcript_source: TranscriptSource,
) -> AsyncIterator[AgentEvent]:
    """Run the agent pipeline against a transcript source.

    ``transcript_source`` accepts either a plain string (single-pass mode
    used by the current SSE GET endpoint) or an ``AsyncIterator`` of
    :class:`TranscriptDelta` instances (streaming mode used once the
    WebSocket + transcription path lands).
    """
    yield _make_event("orchestrator", f"Starting run for meeting '{meeting_id}'.")

    dedup = QuestionDedup()
    buffer_parts: list[str] = []
    tokens_since_last_clarify = 0
    last_clarify_at = monotonic()
    rounds = 0

    async for delta in _as_delta_stream(transcript_source):
        buffer_parts.append(delta.text)
        tokens_since_last_clarify += _approx_tokens(delta.text)
        elapsed = monotonic() - last_clarify_at

        if (
            tokens_since_last_clarify >= CLARIFY_TOKEN_THRESHOLD
            or elapsed >= CLARIFY_DEBOUNCE_SECONDS
        ):
            transcript_so_far = " ".join(buffer_parts)
            async for event in _run_clarifier_round(transcript_so_far, dedup):
                yield event
            rounds += 1
            tokens_since_last_clarify = 0
            last_clarify_at = monotonic()

    if rounds == 0 or tokens_since_last_clarify > 0:
        transcript_so_far = " ".join(buffer_parts) or "(no transcript captured)"
        async for event in _run_clarifier_round(transcript_so_far, dedup):
            yield event
        rounds += 1

    transcript_final = " ".join(buffer_parts) or "(no transcript captured)"
    listener_context = await listener.run(transcript_final)
    synthesis = await synthesizer.run(listener_context)
    communications = await communicator.run(synthesis)
    plan = await planner.run(synthesis)
    if hasattr(plan, "model_dump"):
        plan_payload = plan.model_dump()
    else:
        plan_payload = plan
    assignments = await matcher.run(plan_payload)
    weekly_status = await status.run(
        {
            "synthesis": synthesis,
            "communications": communications,
            "plan": plan_payload,
            "assignments": assignments,
        }
    )

    _ = (communications, assignments, weekly_status)
    yield _make_event(
        "orchestrator",
        f"Scaffold run complete ({rounds} clarifier round(s), {len(dedup)} unique questions).",
    )
