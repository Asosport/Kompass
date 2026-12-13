from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from app import llm
from app.agents import planner
from app.models import Milestone, PlanBundle, SynthesisResult, Task


def _synthesis(weeks: int | None = None) -> SynthesisResult:
    return SynthesisResult(
        project_summary="Client wants a revenue dashboard.",
        objectives=["Ship the dashboard"],
        risks=["Metrics undefined"],
        stakeholders=["CFO"],
        open_questions=["Which KPI?"],
        engagement_weeks=weeks,
    )


def _milestone(name: str = "Discovery complete", week: int = 1) -> Milestone:
    return Milestone(name=name, target_week=week, success_criteria="Sponsor approves the KPI list.")


def _task(tid: str, deps: list[str] | None = None, milestone: str = "Discovery complete") -> Task:
    return Task(
        id=f"t-{tid}",
        title=f"Task {tid}",
        description="Do the thing that moves the milestone.",
        effort="S",
        depends_on=[f"t-{d}" for d in deps or []],
        target_milestone=milestone,
    )


@pytest.mark.parametrize("weeks", [1, 2, 4, 12])
def test_fallback_bundle_is_valid_for_any_length(weeks: int) -> None:
    bundle = planner.fallback_bundle("summary", weeks)
    assert planner.validate_bundle(bundle, weeks) is bundle


def test_fallback_without_key_respects_engagement_length() -> None:
    bundle = asyncio.run(planner.run(_synthesis(weeks=2)))
    assert max(m.target_week for m in bundle.milestones) == 2


def test_validate_rejects_unknown_milestone() -> None:
    bundle = PlanBundle(milestones=[_milestone()], tasks=[_task("a", milestone="Nope")])
    with pytest.raises(ValueError, match="unknown milestone"):
        planner.validate_bundle(bundle, 4)


def test_validate_rejects_dangling_dependency() -> None:
    bundle = PlanBundle(milestones=[_milestone()], tasks=[_task("a", ["ghost"])])
    with pytest.raises(ValueError, match="unknown task"):
        planner.validate_bundle(bundle, 4)


def test_validate_rejects_cycle() -> None:
    bundle = PlanBundle(milestones=[_milestone()], tasks=[_task("a", ["b"]), _task("b", ["a"])])
    with pytest.raises(ValueError, match="cycle"):
        planner.validate_bundle(bundle, 4)


def test_validate_rejects_milestone_after_engagement_end() -> None:
    bundle = PlanBundle(milestones=[_milestone(week=6)], tasks=[_task("a")])
    with pytest.raises(ValueError, match="week 6"):
        planner.validate_bundle(bundle, 4)


def test_task_id_must_be_kebab_case() -> None:
    with pytest.raises(ValidationError):
        _task("Not Kebab")


def test_llm_plan_is_used_when_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)
    good = PlanBundle(milestones=[_milestone()], tasks=[_task("a"), _task("b", ["a"])])

    async def fake_reason(**_: object) -> PlanBundle:
        return good

    monkeypatch.setattr(llm, "reason", fake_reason)
    assert asyncio.run(planner.run(_synthesis())) is good


def test_invalid_llm_plan_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)
    bad = PlanBundle(milestones=[_milestone()], tasks=[_task("a", ["a"])])

    async def fake_reason(**_: object) -> PlanBundle:
        return bad

    monkeypatch.setattr(llm, "reason", fake_reason)
    result = asyncio.run(planner.run(_synthesis()))
    assert result is not bad
    assert result.milestones[0].name == "Discovery complete"
