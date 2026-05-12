from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AgentEvent(BaseModel):
    event: str = Field(description="SSE event name.")
    source: str = Field(description="Agent or subsystem that produced the event.")
    message: str = Field(description="Human-readable status message.")
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ClarificationItem(BaseModel):
    priority: Literal["high", "medium", "low"] = "medium"
    question: str
    rationale: str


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

