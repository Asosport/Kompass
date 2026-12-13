"""Clarification Agent: what the consultant should ask before the meeting ends.

Cost stays linear in meeting length: each round sees only the most recent
window of transcript plus the list of questions already on screen, never
the whole transcript again.
"""

from __future__ import annotations

import logging

from app import llm
from app.models import ClarificationBatch, ClarificationItem

logger = logging.getLogger(__name__)

MIN_WORDS_FOR_LLM = 25
WINDOW_WORDS = 1500

SYSTEM_PROMPT = """You are a senior consulting engagement manager listening to a live client meeting.

Your job: list the clarification questions the consultant should ask the client \
BEFORE this meeting ends, so the engagement does not start on unresolved assumptions.

Rules:
- Return 0 to 5 items. Zero is the right answer when nothing new needs asking.
- Every question must be grounded in what the transcript actually says. No generic \
boilerplate ("What is the timeline?") unless the transcript gestures at a deadline \
that needs pinning down.
- Phrase each question so the consultant can read it aloud as-is.
- 'rationale' is one or two sentences on which project risk the answer retires.
- 'high' only when leaving it unanswered today blocks scoping or planning; 'medium' \
when it can wait until the end of the week; 'low' for confirmations.
- Never repeat or rephrase a question from the "already asked" list, and skip \
questions the transcript has since answered.
- Transcripts come from speech recognition and contain errors. Do not invent a \
domain (legal, medical, etc.) from a misheard word.
"""


def _fallback_items(transcript: str) -> list[ClarificationItem]:
    preview = " ".join(transcript.split()[:14]) or "the meeting notes"
    return [
        ClarificationItem(
            priority="high",
            question="What is the exact success metric for this engagement?",
            rationale="The team needs objective acceptance criteria before planning delivery.",
        ),
        ClarificationItem(
            priority="medium",
            question="Which stakeholders must approve the status updates and final deliverable?",
            rationale="A clear approval flow prevents reporting delays and rework.",
        ),
        ClarificationItem(
            priority="low",
            question=f"Can we confirm the scope boundaries implied by: '{preview}…'?",
            rationale="Capturing assumptions early reduces scope drift later.",
        ),
    ]


async def run(context: dict) -> list[ClarificationItem]:
    """Return candidate questions for the current meeting state.

    ``context`` keys: ``recent_text``, ``word_count``, ``document_context``,
    ``asked_questions``.
    """
    transcript = context.get("recent_text") or ""
    word_count = int(context.get("word_count") or len(transcript.split()))
    if word_count < MIN_WORDS_FOR_LLM:
        return []

    if not llm.LLM_AVAILABLE:
        return _fallback_items(transcript)

    asked = context.get("asked_questions") or []
    asked_block = "\n".join(f"- {q}" for q in asked) or "- (none yet)"
    doc = context.get("document_context")
    doc_block = (
        f"\n\nRelevant excerpts from documents shared for this meeting:\n---\n{doc}\n---" if doc else ""
    )

    user_prompt = (
        f"Most recent part of the meeting transcript:\n---\n{transcript}\n---"
        f"{doc_block}\n\n"
        f"Questions already shown to the consultant (do not repeat):\n{asked_block}\n\n"
        "Produce the new clarification questions now."
    )
    try:
        batch = await llm.reason(
            system=SYSTEM_PROMPT,
            user=user_prompt,
            schema=ClarificationBatch,
            max_tokens=4000,
            effort="medium",  # live path: favour latency
        )
    except Exception:
        logger.exception("Clarifier LLM call failed; returning no questions this round.")
        return []
    return batch.items
