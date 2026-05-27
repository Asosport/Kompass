from __future__ import annotations

import logging
import warnings

from app import llm
from app.models import ClarificationBatch, ClarificationItem

logger = logging.getLogger(__name__)

_FALLBACK_WARNING_EMITTED = False
_MIN_WORDS_FOR_LLM = 25
_MIN_WORDS_FOR_FULL_TEXT = 30

SYSTEM_PROMPT = """You are a senior consulting engagement manager embedded in a kickoff meeting.

Your single job: list the clarification questions a consultant should ask the client \
BEFORE this meeting ends so that the engagement does not start with unresolved \
assumptions.

Hard rules:
- Output 3 to 6 items via the emit_structured_output tool. Never return free text.
- Every question must be specific to what the transcript actually says. \
Reject generic boilerplate like "What is the timeline?" unless the transcript \
already gestures at a deadline that needs pinning down.
- Phrase each item as a direct question the consultant can read aloud.
- 'rationale' is one or two sentences explaining what risk this question retires.
- Assign 'high' only when not answering it today blocks planning or scoping. \
'medium' when it can wait until end of week. 'low' for confirmations.
- Never repeat the same underlying ask twice with different wording.
- If the transcript is too short or ambiguous, return one low-priority item asking \
for more meeting context — do not invent a domain (legal, medical, etc.) from homophones.
"""


def _thin_transcript_item() -> list[ClarificationItem]:
    return [
        ClarificationItem(
            priority="low",
            question="Can we capture more of the meeting conversation before generating clarification questions?",
            rationale=(
                "The transcript is still too short to infer project-specific risks; "
                "waiting for more context avoids irrelevant or hallucinated questions."
            ),
        )
    ]


def _fallback_items(transcript_preview: str) -> list[ClarificationItem]:
    preview = transcript_preview or "meeting notes"
    return [
        ClarificationItem(
            priority="high",
            question="What is the exact success metric for this engagement?",
            rationale="The team needs objective acceptance criteria before planning delivery.",
        ),
        ClarificationItem(
            priority="medium",
            question="Which stakeholders must approve weekly status updates?",
            rationale="Approval flow clarity prevents reporting delays and rework.",
        ),
        ClarificationItem(
            priority="low",
            question=f"Can we confirm scope boundaries implied by: '{preview[:90]}...'?",
            rationale="Capturing assumptions early reduces late-sprint scope drift.",
        ),
    ]


def _warn_fallback_once() -> None:
    global _FALLBACK_WARNING_EMITTED
    if _FALLBACK_WARNING_EMITTED:
        return
    _FALLBACK_WARNING_EMITTED = True
    warnings.warn(
        "ANTHROPIC_API_KEY is not set; Clarifier is returning stub questions. "
        "Set the key in backend/.env to enable real clarifications.",
        RuntimeWarning,
        stacklevel=2,
    )


def _transcript_for_prompt(listener_context: dict) -> tuple[str, int]:
    full_text = listener_context.get("full_text") or ""
    preview = listener_context.get("transcript_preview") or full_text[:220]
    word_count = listener_context.get("word_count") or len(full_text.split())
    if word_count >= _MIN_WORDS_FOR_FULL_TEXT and full_text:
        return full_text, word_count
    return preview, word_count


async def run(listener_context: dict) -> list[ClarificationItem]:
    transcript, word_count = _transcript_for_prompt(listener_context)

    if word_count < _MIN_WORDS_FOR_LLM:
        return _thin_transcript_item()

    if not llm.LLM_AVAILABLE:
        _warn_fallback_once()
        return _fallback_items(transcript)

    user_prompt = (
        "Transcript excerpt from the live meeting:\n\n"
        f"---\n{transcript}\n---\n\n"
        "Produce the clarification questions now."
    )

    try:
        batch = await llm.reason(
            system=SYSTEM_PROMPT,
            user=user_prompt,
            schema=ClarificationBatch,
        )
    except Exception:
        logger.exception("Clarifier LLM call failed; returning fallback questions.")
        return _fallback_items(transcript)

    return batch.items
