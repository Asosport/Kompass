from __future__ import annotations

import json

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


async def run(synthesis: dict) -> dict:
    user_content = f"Project synthesis:\n{json.dumps(synthesis, indent=2)}"
    raw = await call_sonnet(_SYSTEM, user_content, max_tokens=2048)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"client_followup_email": raw, "internal_brief": ""}
