from __future__ import annotations

import json

from app.llm import call_sonnet

_SYSTEM = """\
You are the Synthesizer Agent for Kompass, an AI engagement copilot for consulting projects.

Given a meeting transcript and optional document context, extract structured project understanding.
Respond with a JSON object — no markdown, no explanation, just the JSON — with these keys:
- project_summary: string, 2-3 sentences
- objectives: list of strings
- risks: list of strings
- stakeholders: list of strings (names or roles)
- open_questions: list of strings (gaps still unresolved after the meeting)
"""


async def run(listener_context: dict) -> dict:
    transcript = listener_context.get("full_text") or listener_context.get("transcript_preview", "")
    doc_context = listener_context.get("document_context") or ""

    user_parts = [f"Transcript:\n{transcript}"]
    if doc_context:
        user_parts.append(f"Document context:\n{doc_context}")

    raw = await call_sonnet(_SYSTEM, "\n\n".join(user_parts), max_tokens=1024)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {
            "project_summary": raw,
            "objectives": [],
            "risks": [],
            "stakeholders": [],
            "open_questions": [],
        }
