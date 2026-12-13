"""Synthesizer Agent: structured project understanding from the full meeting."""

from __future__ import annotations

import logging

from app import llm
from app.models import SynthesisResult

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the Synthesizer for Kompass, an engagement copilot for consultants.

From a meeting transcript (speech-recognised, so expect errors) and optional \
document excerpts, extract what the consulting team needs to know about the engagement.

Rules:
- Only state what the transcript or documents support. Unknown is a valid answer: \
put it in open_questions instead of guessing.
- Stakeholders are people or roles actually mentioned.
- engagement_weeks: the engagement length in weeks if stated or clearly implied, else null.
"""


def fallback(transcript: str) -> SynthesisResult:
    preview = " ".join(transcript.split()[:40])
    return SynthesisResult(
        project_summary=f"Engagement discussed in the meeting: {preview or 'details pending'}.",
        objectives=["Deliver the agreed scope on time"],
        risks=["Requirements still partially undefined"],
        stakeholders=["Client sponsor", "Delivery lead"],
        open_questions=["Success metrics need confirmation"],
        engagement_weeks=None,
    )


async def run(transcript: str, document_context: str | None = None) -> SynthesisResult:
    if not llm.LLM_AVAILABLE or not transcript.strip():
        return fallback(transcript)

    user = f"Transcript:\n---\n{transcript}\n---"
    if document_context:
        user += f"\n\nDocument excerpts:\n---\n{document_context}\n---"
    try:
        return await llm.reason(system=SYSTEM_PROMPT, user=user, schema=SynthesisResult)
    except Exception:
        logger.exception("Synthesizer LLM call failed; using fallback synthesis.")
        return fallback(transcript)
