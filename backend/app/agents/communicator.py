from __future__ import annotations


async def run(synthesis: dict) -> dict:
    """Draft communication placeholders from synthesized context."""
    _ = synthesis
    return {
        "client_followup_email": "Placeholder draft: client follow-up email will be generated here.",
        "internal_brief": "Placeholder draft: internal team brief will be generated here.",
    }

