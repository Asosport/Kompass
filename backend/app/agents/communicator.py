"""Communicator Agent: client follow-up email and internal brief drafts."""

from __future__ import annotations

import base64
import logging
from email.message import EmailMessage

from app import llm
from app.models import CommunicationDrafts, SynthesisResult

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the Communicator for Kompass, an engagement copilot for consultants.

Given a project synthesis, draft two documents for a human to review before sending:
1. A professional client follow-up email: thank them, recap decisions and \
objectives, list the open questions you need answered, and propose next steps. \
Plain text, no placeholders like [Name] unless the name is genuinely unknown.
2. A concise internal team brief as plain-text bullets: scope, risks, open \
questions, and what the team does next.

Never invent commitments, dates, or numbers that the synthesis does not contain.
"""


def build_eml(subject: str, body: str) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["To"] = ""
    msg["X-Unsent"] = "1"  # opens as an editable draft in Outlook
    msg.set_content(body)
    return msg.as_bytes()


def fallback() -> CommunicationDrafts:
    return CommunicationDrafts(
        email_subject="Follow-up from our kickoff",
        email_body=(
            "Thank you for today's session. We will circulate a summary of the "
            "decisions, open questions, and next steps shortly."
        ),
        internal_brief="- Confirm scope and success metrics\n- Draft plan and assignments",
    )


async def run(synthesis: SynthesisResult) -> CommunicationDrafts:
    if not llm.LLM_AVAILABLE:
        return fallback()
    try:
        return await llm.reason(
            system=SYSTEM_PROMPT,
            user=f"Project synthesis:\n{synthesis.model_dump_json(indent=2)}",
            schema=CommunicationDrafts,
        )
    except Exception:
        logger.exception("Communicator LLM call failed; using fallback drafts.")
        return fallback()


def to_event_payload(drafts: CommunicationDrafts, meeting_id: str) -> dict:
    eml = build_eml(drafts.email_subject, drafts.email_body)
    return {
        "subject": drafts.email_subject,
        "body": drafts.email_body,
        "eml_filename": f"{meeting_id}_client_followup.eml",
        "eml_base64": base64.b64encode(eml).decode("ascii"),
    }
