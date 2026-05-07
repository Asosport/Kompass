from __future__ import annotations


async def run(listener_context: dict) -> dict:
    """Build a minimal synthesized project understanding."""
    return {
        "project_summary": "Scaffold summary: project understanding not yet implemented.",
        "risks": ["Business risks will be extracted after full transcript pipeline is added."],
        "context": listener_context,
    }

