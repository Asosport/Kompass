from __future__ import annotations

import asyncio
from pathlib import Path

from app import orchestrator
from app.models import AgentEvent

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample_meetings" / "kickoff_transcript.txt"


def test_sample_transcript_emits_full_pipeline() -> None:
    async def run() -> list[AgentEvent]:
        text = SAMPLE.read_text(encoding="utf-8")
        return [e async for e in orchestrator.stream_run("kickoff-001", text)]

    events = asyncio.run(run())
    kinds = {e.event for e in events}
    assert {"clarification", "synthesis", "draft_email", "plan", "status", "done"} <= kinds
    status = next(e for e in events if e.event == "status")
    assert status.data and status.data["docx_base64"]
