from __future__ import annotations

import io
import json
from datetime import date

from docx import Document
from docx.shared import Pt

from app import llm
from app.llm import call_sonnet

_SYSTEM = """\
You are the Status Agent for Kompass, an AI engagement copilot for consulting projects.

Given a project snapshot (synthesis, communications, plan, assignments), draft a concise weekly status update.
Respond with a JSON object — no markdown wrapper, just the JSON — with these keys:
- headline: string (one sentence, overall status)
- accomplishments: list of strings (what was completed this week)
- next_steps: list of strings (planned for next week)
- risks: list of strings (current risks to delivery)
- blockers: list of strings (items blocking progress, empty list if none)
"""


def _build_docx(status: dict, week_label: str) -> bytes:
    doc = Document()

    title = doc.add_heading(f"Weekly Status Update — {week_label}", level=1)
    title.runs[0].font.size = Pt(16)

    doc.add_paragraph(status.get("headline", ""))

    sections = [
        ("accomplishments", "Accomplishments"),
        ("next_steps", "Next Steps"),
        ("risks", "Risks"),
        ("blockers", "Blockers"),
    ]
    for key, heading in sections:
        doc.add_heading(heading, level=2)
        items = status.get(key, [])
        if items:
            for item in items:
                doc.add_paragraph(item, style="List Bullet")
        else:
            doc.add_paragraph("None.", style="List Bullet")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def run(orchestration_snapshot: dict) -> dict:
    if not llm.LLM_AVAILABLE:
        status = {
            "headline": "Kickoff complete; planning in progress.",
            "accomplishments": ["Held client kickoff meeting"],
            "next_steps": ["Finalize plan and assignments"],
            "risks": ["Scope details still being confirmed"],
            "blockers": [],
        }
    else:
        user_content = f"Project snapshot:\n{json.dumps(orchestration_snapshot, indent=2)}"
        raw = await call_sonnet(_SYSTEM, user_content, max_tokens=1024)
        try:
            status = json.loads(raw)
        except json.JSONDecodeError:
            status = {
                "headline": raw,
                "accomplishments": [],
                "next_steps": [],
                "risks": [],
                "blockers": [],
            }

    week_label = date.today().strftime("Week of %B %d, %Y")
    docx_bytes = _build_docx(status, week_label)

    return {
        "weekly_status": status,
        # hex-encoded so the dict stays JSON-serialisable through the orchestrator
        "docx_bytes": docx_bytes.hex(),
        "week_label": week_label,
    }
