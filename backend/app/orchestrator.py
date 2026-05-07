from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

from app.agents import clarifier, communicator, listener, matcher, planner, status, synthesizer
from app.models import AgentEvent


def _make_event(source: str, message: str) -> AgentEvent:
    return AgentEvent(
        event="update",
        source=source,
        message=message,
        timestamp=datetime.utcnow(),
    )


async def stream_run(meeting_id: str, transcript_text: str) -> AsyncIterator[AgentEvent]:
    yield _make_event("orchestrator", f"Starting run for meeting '{meeting_id}'.")

    listener_context = await listener.run(transcript_text)
    yield _make_event("listener", "Listener extracted initial transcript context.")

    clarifications = await clarifier.run(listener_context)
    for item in clarifications:
        yield AgentEvent(
            event="clarification",
            source="clarifier",
            message=item.question,
            timestamp=datetime.utcnow(),
        )

    synthesis = await synthesizer.run(listener_context)
    communications = await communicator.run(synthesis)
    plan = await planner.run(synthesis)
    assignments = await matcher.run(plan)
    weekly_status = await status.run(
        {
            "synthesis": synthesis,
            "communications": communications,
            "plan": plan,
            "assignments": assignments,
        }
    )

    _ = (communications, assignments, weekly_status)
    yield _make_event("orchestrator", "Scaffold run complete.")

