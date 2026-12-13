"""Team Matcher Agent: who should own each task.

With a team roster it assigns tasks to named people. Without one it can
only suggest a role per task, and the output says so (``mode: "roles"``)
instead of pretending it knows the team.
"""

from __future__ import annotations

import logging

from app import llm
from app.models import AssignmentBatch, PlanBundle, TeamMember

logger = logging.getLogger(__name__)

DEFAULT_ROLES = ["engagement lead", "analyst", "project manager", "developer", "designer", "qa"]

SYSTEM_PROMPT = """You are a delivery lead assigning engagement tasks.

Assign every task in the plan exactly once.
- If a team roster is given, the assignee must be one of the roster names, \
chosen by role fit and a balanced load.
- If no roster is given, the assignee is the role best suited to the task, \
picked from the listed roles.
- rationale: one sentence on why this assignee fits.
"""


def _fallback(plan: PlanBundle, team: list[TeamMember]) -> list[dict]:
    pool = [m.name for m in team] or DEFAULT_ROLES[:4]
    return [
        {
            "task_id": task.id,
            "title": task.title,
            "assignee": pool[i % len(pool)],
            "rationale": "Round-robin placeholder: no LLM available to match skills.",
        }
        for i, task in enumerate(plan.tasks)
    ]


async def run(plan: PlanBundle, team: list[TeamMember] | None = None) -> dict:
    team = team or []
    mode = "team" if team else "roles"
    titles = {t.id: t.title for t in plan.tasks}

    if not llm.LLM_AVAILABLE:
        return {"mode": mode, "assignments": _fallback(plan, team)}

    if team:
        roster = "\n".join(f"- {m.name}" + (f" ({m.role})" if m.role else "") for m in team)
        who = f"Team roster:\n{roster}"
    else:
        who = "No roster given. Roles to choose from: " + ", ".join(DEFAULT_ROLES)
    user = f"{who}\n\nPlan:\n{plan.model_dump_json(indent=2)}"

    try:
        batch = await llm.reason(system=SYSTEM_PROMPT, user=user, schema=AssignmentBatch, effort="medium")
    except Exception:
        logger.exception("Matcher LLM call failed; using fallback assignments.")
        return {"mode": mode, "assignments": _fallback(plan, team)}

    allowed = {m.name for m in team}
    assignments = []
    for a in batch.assignments:
        if a.task_id not in titles or (allowed and a.assignee not in allowed):
            logger.warning("Dropping invalid assignment %s -> %s", a.task_id, a.assignee)
            continue
        assignments.append({**a.model_dump(), "title": titles[a.task_id]})
    return {"mode": mode, "assignments": assignments}
