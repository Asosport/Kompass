from __future__ import annotations

from app.models import ClarificationItem


async def run(listener_context: dict) -> list[ClarificationItem]:
    """Generate prioritized clarification prompts from listener output."""
    preview = listener_context.get("transcript_preview") or "meeting notes"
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

