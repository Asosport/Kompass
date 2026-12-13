"""Status Agent: a client-ready status update plus a .docx export.

Right after a kickoff there is no week of activity to report, so the prompt
forbids inventing progress: accomplishments are only what the snapshot
evidences (usually just the kickoff itself).
"""

from __future__ import annotations

import base64
import io
import json
import logging
from datetime import UTC, datetime

from docx import Document
from docx.shared import Pt

from app import llm
from app.models import StatusUpdate

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the Status agent for Kompass, an engagement copilot for consultants.

From a project snapshot (synthesis, plan, assignments), draft a short status update \
for the client sponsor.

Rules:
- accomplishments: only things the snapshot shows are actually done. If this \
snapshot comes straight after a kickoff meeting, the kickoff itself may be the \
only accomplishment. Never invent progress.
- next_steps: the first tasks from the plan, in order.
- risks and blockers: from the synthesis; blockers is empty if nothing blocks work.
"""


def build_docx(status: StatusUpdate, title: str) -> bytes:
    doc = Document()
    heading = doc.add_heading(title, level=1)
    heading.runs[0].font.size = Pt(16)
    doc.add_paragraph(status.headline)
    for heading_text, items in (
        ("Accomplishments", status.accomplishments),
        ("Next steps", status.next_steps),
        ("Risks", status.risks),
        ("Blockers", status.blockers),
    ):
        doc.add_heading(heading_text, level=2)
        for item in items or ["None."]:
            doc.add_paragraph(item, style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def fallback() -> StatusUpdate:
    return StatusUpdate(
        headline="Kickoff complete; planning in progress.",
        accomplishments=["Held the client kickoff meeting"],
        next_steps=["Confirm success metrics", "Finalise plan and assignments"],
        risks=["Scope details still being confirmed"],
        blockers=[],
    )


async def run(snapshot: dict) -> dict:
    status = fallback()
    if llm.LLM_AVAILABLE:
        try:
            status = await llm.reason(
                system=SYSTEM_PROMPT,
                user=f"Project snapshot:\n{json.dumps(snapshot, indent=2)}",
                schema=StatusUpdate,
                effort="medium",
            )
        except Exception:
            logger.exception("Status LLM call failed; using fallback status.")

    title = datetime.now(UTC).strftime("Status update, week of %d %B %Y")
    docx = build_docx(status, title)
    return {
        **status.model_dump(),
        "title": title,
        "docx_base64": base64.b64encode(docx).decode("ascii"),
    }
