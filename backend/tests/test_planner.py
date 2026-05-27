from __future__ import annotations

import asyncio
import warnings

import pytest

from app import llm
from app.agents import planner
from app.models import Milestone, PlanBundle, Task


@pytest.fixture(autouse=True)
def _reset_fallback_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(planner, "_FALLBACK_WARNING_EMITTED", False)


def test_fallback_bundle_is_valid() -> None:
    bundle = planner._fallback_bundle("Client wants a dashboard.")
    bundle_validated = planner._validate_bundle(bundle)
    assert isinstance(bundle_validated, PlanBundle)


def test_planner_fallback_when_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        bundle = asyncio.run(
            planner.run({"project_summary": "Dashboard rollout for ACME"})
        )

    assert isinstance(bundle, PlanBundle)
    assert 2 <= len(bundle.milestones) <= 4
    assert 3 <= len(bundle.tasks) <= 12

    fallback_warnings = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert fallback_warnings, "Expected a RuntimeWarning when ANTHROPIC_API_KEY is missing."


def test_planner_uses_llm_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)

    fixture = PlanBundle(
        milestones=[
            Milestone(
                name="Discovery complete",
                target_week="Week 19",
                success_criteria="Stakeholders and metrics signed off in writing.",
            ),
            Milestone(
                name="Drafts ready",
                target_week="Week 20",
                success_criteria="Client follow-up and internal brief drafts circulated.",
            ),
        ],
        tasks=[
            Task(
                id="confirm-metrics",
                title="Confirm metrics with sponsor",
                description="Translate goals into measurable acceptance criteria.",
                effort="M",
                depends_on=[],
                target_milestone="Discovery complete",
            ),
            Task(
                id="draft-followup",
                title="Draft client follow-up",
                description="Summarise decisions and open questions for the sponsor.",
                effort="S",
                depends_on=["confirm-metrics"],
                target_milestone="Drafts ready",
            ),
            Task(
                id="draft-brief",
                title="Draft internal brief",
                description="One-pager aligning the delivery team on scope and risks.",
                effort="S",
                depends_on=["confirm-metrics"],
                target_milestone="Drafts ready",
            ),
        ],
    )

    calls: list[dict] = []

    async def fake_reason(*, system: str, user: str, schema: type, max_tokens: int = 2048) -> PlanBundle:
        calls.append({"system": system, "user": user, "schema": schema})
        return fixture

    monkeypatch.setattr(llm, "reason", fake_reason)

    bundle = asyncio.run(
        planner.run(
            {
                "project_summary": "Build a customer dashboard.",
                "risks": ["Scope is vague.", "Approval path unclear."],
            }
        )
    )

    assert bundle == fixture
    assert len(calls) == 1
    assert calls[0]["schema"] is PlanBundle
    assert "dashboard" in calls[0]["user"].lower()
    assert "scope is vague" in calls[0]["user"].lower()


def test_planner_falls_back_when_llm_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)

    async def boom(*, system: str, user: str, schema: type) -> PlanBundle:
        raise RuntimeError("simulated upstream failure")

    monkeypatch.setattr(llm, "reason", boom)

    bundle = asyncio.run(planner.run({"project_summary": "anything"}))

    assert isinstance(bundle, PlanBundle)
    assert len(bundle.tasks) >= 3


def test_planner_falls_back_on_invalid_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)

    broken = PlanBundle(
        milestones=[
            Milestone(
                name="Discovery complete",
                target_week="Week 19",
                success_criteria="Stakeholders and metrics signed off in writing.",
            ),
            Milestone(
                name="Drafts ready",
                target_week="Week 20",
                success_criteria="Client follow-up drafts circulated.",
            ),
        ],
        tasks=[
            Task(
                id="confirm-metrics",
                title="Confirm metrics with sponsor",
                description="Translate goals into measurable acceptance criteria.",
                effort="M",
                depends_on=["does-not-exist"],
                target_milestone="Discovery complete",
            ),
            Task(
                id="draft-followup",
                title="Draft client follow-up",
                description="Summarise decisions and open questions for the sponsor.",
                effort="S",
                depends_on=[],
                target_milestone="Drafts ready",
            ),
            Task(
                id="draft-brief",
                title="Draft internal brief",
                description="One-pager aligning the delivery team.",
                effort="S",
                depends_on=[],
                target_milestone="Drafts ready",
            ),
        ],
    )

    async def fake_reason(*, system: str, user: str, schema: type, max_tokens: int = 2048) -> PlanBundle:
        return broken

    monkeypatch.setattr(llm, "reason", fake_reason)

    bundle = asyncio.run(planner.run({"project_summary": "anything"}))

    assert isinstance(bundle, PlanBundle)
    assert all(
        all(dep in {t.id for t in bundle.tasks} for dep in task.depends_on)
        for task in bundle.tasks
    ), "Fallback bundle must have resolvable dependencies."


def test_validate_bundle_rejects_unknown_milestone() -> None:
    bundle = PlanBundle(
        milestones=[
            Milestone(
                name="Discovery complete",
                target_week="Week 19",
                success_criteria="Stakeholders and metrics signed off in writing.",
            ),
            Milestone(
                name="Drafts ready",
                target_week="Week 20",
                success_criteria="Client follow-up drafts circulated.",
            ),
        ],
        tasks=[
            Task(
                id="confirm-metrics",
                title="Confirm metrics with sponsor",
                description="Translate goals into measurable acceptance criteria.",
                effort="M",
                depends_on=[],
                target_milestone="Ghost milestone",
            ),
            Task(
                id="draft-followup",
                title="Draft client follow-up",
                description="Summarise decisions and open questions for the sponsor.",
                effort="S",
                depends_on=[],
                target_milestone="Drafts ready",
            ),
            Task(
                id="draft-brief",
                title="Draft internal brief",
                description="One-pager aligning the delivery team on scope and risks.",
                effort="S",
                depends_on=[],
                target_milestone="Drafts ready",
            ),
        ],
    )
    with pytest.raises(ValueError):
        planner._validate_bundle(bundle)


def test_task_id_must_be_kebab_case() -> None:
    with pytest.raises(ValueError):
        Task(
            id="Confirm Metrics",  # spaces + capitals
            title="Confirm metrics with sponsor",
            description="Translate goals into measurable acceptance criteria.",
            effort="M",
            depends_on=[],
            target_milestone="Discovery complete",
        )
