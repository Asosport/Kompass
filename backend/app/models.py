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

