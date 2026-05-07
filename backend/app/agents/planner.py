from __future__ import annotations


async def run(synthesis: dict) -> dict:
    """Produce task and milestone placeholders."""
    _ = synthesis
    return {
        "milestones": [
            {"name": "Discovery complete", "target_week": "Week 19"},
            {"name": "Draft outputs complete", "target_week": "Week 20"},
        ],
        "tasks": ["Define final success metrics", "Confirm stakeholders and approval flow"],
    }

