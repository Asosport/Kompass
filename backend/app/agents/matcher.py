from __future__ import annotations

import logging
import warnings

from app import llm
from app.models import AssignmentBatch

logger = logging.getLogger(__name__)
_FALLBACK_WARNING_EMITTED = False

SYSTEM_PROMPT = """You are a delivery lead assigning tasks for a 4-week consulting engagement.

Given a plan with milestones and tasks, assign each task to one role:
lead, analyst, pm, designer, developer, or qa.

Respond via the structured output tool with one assignment per task in the plan.
Each assignment needs task_id, title (from the plan), assignee (role name), and a one-sentence rationale.
"""


def _fallback_assignments(plan: dict) -> dict:
    tasks = plan.get("tasks", [])
    roles = ["lead", "analyst", "pm", "designer"]
    assignments = []
    for i, task in enumerate(tasks):
        tid = task.get("id", f"task-{i}")
        title = task.get("title", tid)
        assignments.append(
            {
                "task_id": tid,
                "title": title,
                "assignee": roles[i % len(roles)],
                "rationale": f"Default assignment for '{title}' based on effort and milestone.",
            }
        )
    return {"assignments": assignments}


def _warn_fallback_once() -> None:
    global _FALLBACK_WARNING_EMITTED
    if _FALLBACK_WARNING_EMITTED:
        return
    _FALLBACK_WARNING_EMITTED = True
    warnings.warn(
        "ANTHROPIC_API_KEY is not set; Matcher is returning stub assignments.",
        RuntimeWarning,
        stacklevel=2,
    )


async def run(plan: dict) -> dict:
    if not llm.LLM_AVAILABLE:
        _warn_fallback_once()
        return _fallback_assignments(plan)

    import json

    user_content = f"Plan:\n{json.dumps(plan, indent=2)}"
    try:
        batch = await llm.reason(
            system=SYSTEM_PROMPT,
            user=user_content,
            schema=AssignmentBatch,
        )
        return {
            "assignments": [a.model_dump() for a in batch.assignments],
        }
    except Exception:
        logger.exception("Matcher LLM call failed; returning fallback assignments.")
        return _fallback_assignments(plan)
