from __future__ import annotations


async def run(plan: dict) -> dict:
    """Assign placeholder tasks to generic teammates."""
    tasks = plan.get("tasks", [])
    assignments = [{"task": task, "assignee": "unassigned"} for task in tasks]
    return {"assignments": assignments}

