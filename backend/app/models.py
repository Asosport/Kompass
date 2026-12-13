from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

Speaker = Literal["consultant", "client", "unknown"]


def _now() -> datetime:
    return datetime.now(UTC)


class AgentEvent(BaseModel):
    event: str = Field(description="SSE event name.")
    source: str = Field(description="Agent or subsystem that produced the event.")
    message: str = Field(description="Human-readable status message.")
    timestamp: datetime = Field(default_factory=_now)
    data: dict | None = Field(
        default=None,
        description="Structured payload for the event type (clarification, plan, etc.).",
    )


class TranscriptDelta(BaseModel):
    """A chunk of new transcript text streaming into the orchestrator.

    ``source`` is the audio channel: ``consultant`` is the local mic,
    ``client`` is the shared meeting-window audio, ``unknown`` is pasted text.
    Times are seconds from the start of that channel's audio.
    """

    text: str = Field(min_length=1)
    source: Speaker = "unknown"
    start_seconds: float = Field(default=0.0, ge=0.0)
    end_seconds: float = Field(default=0.0, ge=0.0)


class TeamMember(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(default="", max_length=80)


# --- Clarifier ------------------------------------------------------------


class ClarificationItem(BaseModel):
    priority: Literal["high", "medium", "low"] = Field(
        description=(
            "'high' means ask before the meeting ends, 'medium' means ask this "
            "week, 'low' means nice to confirm."
        ),
    )
    question: str = Field(
        min_length=10,
        description="The exact question the consultant should ask the client, phrased directly.",
    )
    rationale: str = Field(
        min_length=10,
        description="One or two sentences on which project risk answering this retires.",
    )


class ClarificationBatch(BaseModel):
    items: list[ClarificationItem] = Field(max_length=8)


# --- Synthesizer ----------------------------------------------------------


class SynthesisResult(BaseModel):
    project_summary: str = Field(description="2-3 sentences describing the engagement.")
    objectives: list[str]
    risks: list[str]
    stakeholders: list[str] = Field(description="Names or roles mentioned.")
    open_questions: list[str] = Field(description="Gaps still unresolved after the meeting.")
    engagement_weeks: int | None = Field(
        default=None,
        ge=1,
        le=104,
        description="Engagement length in weeks if stated or clearly implied, else null.",
    )


# --- Communicator ---------------------------------------------------------


class CommunicationDrafts(BaseModel):
    email_subject: str = Field(description="Subject line of the client follow-up email.")
    email_body: str = Field(description="Full plain-text body of the client follow-up email.")
    internal_brief: str = Field(description="Concise internal team brief, plain-text bullets.")


# --- Planner --------------------------------------------------------------


class Milestone(BaseModel):
    name: str = Field(
        min_length=3,
        description="Short, verifiable outcome label (e.g. 'Discovery complete').",
    )
    target_week: int = Field(
        ge=1,
        le=104,
        description="Engagement week (1 = the first week) in which this milestone closes.",
    )
    success_criteria: str = Field(
        min_length=10,
        description="One sentence describing the verifiable outcome that closes the milestone.",
    )


class Task(BaseModel):
    id: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[a-z0-9][a-z0-9-]*$",
        description="kebab-case slug, unique within the plan.",
    )
    title: str = Field(min_length=4, max_length=120)
    description: str = Field(min_length=10)
    effort: Literal["S", "M", "L"] = Field(
        description="S = under half a day, M = up to two days, L = more than two days.",
    )
    depends_on: list[str] = Field(
        default_factory=list,
        description="Slug ids of tasks that must close before this one starts.",
    )
    target_milestone: str = Field(description="Name of a milestone in this same plan.")


class PlanBundle(BaseModel):
    milestones: list[Milestone] = Field(min_length=1, max_length=8)
    tasks: list[Task] = Field(min_length=1, max_length=25)


# --- Matcher --------------------------------------------------------------


class TaskAssignment(BaseModel):
    task_id: str = Field(min_length=2, max_length=64)
    assignee: str = Field(
        min_length=2,
        description="A team member's name when a roster is given, otherwise a suggested role.",
    )
    rationale: str = Field(min_length=10)


class AssignmentBatch(BaseModel):
    assignments: list[TaskAssignment] = Field(max_length=25)


# --- Status ---------------------------------------------------------------


class StatusUpdate(BaseModel):
    headline: str = Field(description="One sentence, overall status.")
    accomplishments: list[str] = Field(description="Only work evidenced in the snapshot.")
    next_steps: list[str]
    risks: list[str]
    blockers: list[str]


# --- Rolling meeting context ----------------------------------------------


class SegmentRecord(BaseModel):
    speaker: str
    text: str
    start: float
    end: float


class ListenerContext(BaseModel):
    """Rolling transcript state built up by the orchestrator."""

    segments: list[SegmentRecord] = Field(default_factory=list)
    full_text: str = ""
    word_count: int = 0
    speakers: list[str] = Field(default_factory=list)
    document_context: str | None = None

    def add(self, delta: TranscriptDelta) -> None:
        self.segments.append(
            SegmentRecord(
                speaker=delta.source,
                text=delta.text,
                start=delta.start_seconds,
                end=delta.end_seconds,
            )
        )
        line = delta.text if delta.source == "unknown" else f"[{delta.source}] {delta.text}"
        self.full_text = f"{self.full_text}\n{line}" if self.full_text else line
        self.word_count += len(delta.text.split())
        if delta.source not in self.speakers:
            self.speakers.append(delta.source)

    def recent_text(self, max_words: int) -> str:
        """The tail of the transcript, at most ``max_words`` words."""
        words = self.full_text.split(" ")
        if len(words) <= max_words:
            return self.full_text
        return "… " + " ".join(words[-max_words:])
