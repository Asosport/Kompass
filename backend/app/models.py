from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AgentEvent(BaseModel):
    event: str = Field(description="SSE event name.")
    source: str = Field(description="Agent or subsystem that produced the event.")
    message: str = Field(description="Human-readable status message.")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    data: dict | None = Field(
        default=None,
        description="Structured payload for the event type (clarification, plan, etc.).",
    )


class TranscriptDelta(BaseModel):
    """A chunk of new transcript text streaming into the orchestrator.

    Emitted by ``transcription.stream_transcribe`` (Lawer's lane) and any
    test driver. ``source`` matches the audio capture labels coming from
    the frontend (``consultant`` / ``client``); ``unknown`` lets ad-hoc
    transcripts flow through without forcing speaker attribution.
    """

    text: str = Field(min_length=1, description="New transcript text since the last delta.")
    source: Literal["consultant", "client", "unknown"] = Field(
        default="unknown",
        description="Speaker channel the chunk originated from.",
    )
    start_seconds: float = Field(default=0.0, ge=0.0)
    end_seconds: float = Field(default=0.0, ge=0.0)


class ClarificationItem(BaseModel):
    priority: Literal["high", "medium", "low"] = Field(
        default="medium",
        description=(
            "Urgency of the question. 'high' means ask before the meeting "
            "ends, 'medium' means ask this week, 'low' means nice to confirm."
        ),
    )
    question: str = Field(
        description=(
            "The exact clarification question the consultant should ask the "
            "client. Phrase it as a direct question, not a summary."
        ),
        min_length=10,
    )
    rationale: str = Field(
        description=(
            "Short reason why answering this question now reduces project "
            "risk. One or two sentences."
        ),
        min_length=10,
    )


class ClarificationBatch(BaseModel):
    """Container the LLM populates in a single tool call.

    Bounded list size keeps the panel readable and the response token-cheap.
    """

    items: list[ClarificationItem] = Field(min_length=1, max_length=8)


class Milestone(BaseModel):
    name: str = Field(
        min_length=3,
        description="Short, action-oriented milestone label (e.g. 'Discovery complete').",
    )
    target_week: Literal["Week 18", "Week 19", "Week 20", "Week 21"] = Field(
        description="Which engagement week this milestone is expected to close.",
    )
    success_criteria: str = Field(
        min_length=10,
        description="Single sentence describing the verifiable outcome that closes the milestone.",
    )


class Task(BaseModel):
    id: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[a-z0-9][a-z0-9-]*$",
        description="kebab-case slug, unique within a PlanBundle.",
    )
    title: str = Field(min_length=4, max_length=120)
    description: str = Field(min_length=10)
    effort: Literal["S", "M", "L"] = Field(
        description=(
            "Rough effort estimate. S = under half a day, M = up to two days, "
            "L = more than two days (consider splitting before assigning)."
        ),
    )
    depends_on: list[str] = Field(
        default_factory=list,
        description="Slug ids of tasks that must close before this one starts.",
    )
    target_milestone: str = Field(
        description="Name of the milestone this task contributes to. Must match an entry in milestones.",
    )


class PlanBundle(BaseModel):
    """Milestones + tasks produced by the Planner Agent.

    Bounds are tight on purpose: a 4-week consulting engagement should not
    need more than a handful of milestones or a dozen top-level tasks at
    plan time. Anything more granular belongs to the matcher and weekly
    status passes.
    """

    milestones: list[Milestone] = Field(min_length=2, max_length=4)
    tasks: list[Task] = Field(min_length=3, max_length=12)


class SegmentRecord(BaseModel):
    speaker: str
    text: str
    start: float
    end: float


class ListenerContext(BaseModel):
    """Rolling context emitted by the Listener Agent as transcript segments arrive."""

    segments: list[SegmentRecord] = Field(default_factory=list)
    full_text: str = ""
    word_count: int = 0
    speakers: list[str] = Field(default_factory=list)
    document_context: str | None = None
    # Rough token estimate used by the orchestrator for the debounce trigger.
    token_estimate: int = 0


class TaskAssignment(BaseModel):
    task_id: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=4)
    assignee: str = Field(
        min_length=2,
        description="Named role or teammate (e.g. lead, analyst, pm).",
    )
    rationale: str = Field(min_length=10)


class AssignmentBatch(BaseModel):
    assignments: list[TaskAssignment] = Field(min_length=1, max_length=20)
