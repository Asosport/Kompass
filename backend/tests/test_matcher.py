from __future__ import annotations

import asyncio

import pytest

from app import llm
from app.agents import matcher, planner
from app.models import AssignmentBatch, TaskAssignment, TeamMember


def test_without_roster_reports_role_mode() -> None:
    result = asyncio.run(matcher.run(planner.fallback_bundle("x")))
    assert result["mode"] == "roles"


def test_fallback_uses_roster_names() -> None:
    team = [TeamMember(name="Ana", role="lead"), TeamMember(name="Bo", role="analyst")]
    result = asyncio.run(matcher.run(planner.fallback_bundle("x"), team))
    assert result["mode"] == "team"
    assert {a["assignee"] for a in result["assignments"]} <= {"Ana", "Bo"}


def test_assignees_outside_roster_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)
    plan = planner.fallback_bundle("x")
    first = plan.tasks[0].id

    async def fake_reason(**_: object) -> AssignmentBatch:
        return AssignmentBatch(
            assignments=[
                TaskAssignment(task_id=first, assignee="Ana", rationale="Leads the client relationship."),
                TaskAssignment(task_id=first, assignee="Ghost", rationale="Not on the team at all."),
                TaskAssignment(task_id="made-up", assignee="Ana", rationale="Task does not exist."),
            ]
        )

    monkeypatch.setattr(llm, "reason", fake_reason)
    result = asyncio.run(matcher.run(plan, [TeamMember(name="Ana")]))
    assert [(a["task_id"], a["assignee"]) for a in result["assignments"]] == [(first, "Ana")]
    assert result["assignments"][0]["title"] == plan.tasks[0].title
