from __future__ import annotations

import base64
import json
from email.message import EmailMessage
from pathlib import Path

from app import llm
from app.llm import call_sonnet

_SYSTEM = """\
You are the Communicator Agent for Kompass, an AI engagement copilot for consulting projects.

Given a project synthesis, draft two documents for human review:
1. A professional client follow-up email. Include a Subject: line at the top, then the full email body.
2. A concise internal team brief (bullet points, plain text).

Respond with a JSON object — no markdown wrapper, just the JSON — with these keys:
- client_followup_email: string (Subject line + full email body)
- internal_brief: string (plain text, bullet points)
"""


def _strip_json_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    return text.strip()


def _parse_communicator_json(raw: str) -> dict:
    text = _strip_json_fence(raw)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {"client_followup_email": raw, "internal_brief": ""}


def _parse_subject(email_text: str) -> tuple[str, str]:
    lines = email_text.strip().splitlines()
    if lines and lines[0].lower().startswith("subject:"):
        return lines[0].split(":", 1)[1].strip(), "\n".join(lines[1:]).strip()
    return "Follow-up from our kickoff", email_text.strip()


def _build_eml(subject: str, body: str) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "consultant@kompass.local"
    msg["To"] = "client@example.com"
    msg.set_content(body)
    return msg.as_bytes()


async def run(synthesis: dict, meeting_id: str = "default") -> dict:
    if not llm.LLM_AVAILABLE:
        email = "Subject: Kickoff follow-up\n\nThank you for today's session. We will circulate next steps shortly."
        subject, body = _parse_subject(email)
        eml_bytes = _build_eml(subject, body)
        return {
            "client_followup_email": email,
            "internal_brief": "- Confirm scope\n- Draft plan",
            "eml_filename": f"{meeting_id}_client_followup.eml",
            "eml_base64": base64.b64encode(eml_bytes).decode("ascii"),
        }

    user_content = f"Project synthesis:\n{json.dumps(synthesis, indent=2)}"
    raw = await call_sonnet(_SYSTEM, user_content, max_tokens=2048)
    parsed = _parse_communicator_json(raw)

    email_text = str(parsed.get("client_followup_email", "") or "").strip()
    if not email_text and isinstance(parsed.get("client_followup_email"), str):
        email_text = parsed["client_followup_email"]
    subject, body = _parse_subject(email_text)
    eml_bytes = _build_eml(subject, body)
    eml_filename = f"{meeting_id}_client_followup.eml"

    drafts_dir = Path("data/drafts") / meeting_id
    if drafts_dir.parent.exists():
        drafts_dir.mkdir(parents=True, exist_ok=True)
        (drafts_dir / eml_filename).write_bytes(eml_bytes)

    return {
        "client_followup_email": email_text,
        "email_subject": subject,
        "email_body": body,
        "internal_brief": str(parsed.get("internal_brief", "") or "").strip(),
        "eml_filename": eml_filename,
        "eml_base64": base64.b64encode(eml_bytes).decode("ascii"),
    }
