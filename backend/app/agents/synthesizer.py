from __future__ import annotations

import json

from app import llm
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


def _fallback(listener_context: dict) -> dict:
    preview = (listener_context.get("full_text") or "")[:200]
    return {
        "project_summary": f"Engagement discussed in kickoff: {preview or 'details pending'}.",
        "objectives": ["Deliver agreed scope on time"],
        "risks": ["Requirements still partially undefined"],
        "stakeholders": ["Client sponsor", "Delivery lead"],
        "open_questions": ["Success metrics need confirmation"],
    }


async def run(listener_context: dict) -> dict:
    transcript = listener_context.get("full_text") or listener_context.get("transcript_preview", "")
    doc_context = listener_context.get("document_context") or ""

    if not llm.LLM_AVAILABLE:
        return _fallback(listener_context)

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
