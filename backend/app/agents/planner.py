"""Planner Agent: milestones and tasks for the engagement.

The LLM returns a ``PlanBundle`` through structured outputs; ``validate_bundle``
then checks what the schema cannot (dangling milestone/dependency references,
cycles, milestones past the end of the engagement). Anything invalid falls
back to a deterministic plan so downstream agents always get the same shape.
"""

from __future__ import annotations

import logging

from app import llm
from app.models import Milestone, PlanBundle, SynthesisResult, Task

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior delivery lead planning a consulting engagement.

You get a project synthesis (summary, objectives, risks, open questions) and the \
engagement length in weeks. Produce milestones and tasks that close the engagement on time.

Rules:
- 2 to 6 milestones. Each is a verifiable outcome, not a phase name \
("Discovery complete" is good; "Discovery" is not). target_week is the engagement \
week (1 = first week) and must not exceed the engagement length.
- 3 to 20 tasks. Each is something one person can finish; split anything bigger.
- Task ids are unique kebab-case slugs (e.g. 'confirm-stakeholders').
- effort: S under half a day, M up to two days, L more than two days. Prefer S/M.
- depends_on only references slugs in this plan. No cycles.
- target_milestone must exactly match the name of a milestone in this plan.
- No filler tasks ("Set up project management", "Hold kickoff"). Every task moves \
a milestone forward. Turn the open questions into tasks where they block work.
"""

DEFAULT_ENGAGEMENT_WEEKS = 4


def fallback_bundle(synthesis_summary: str, weeks: int = DEFAULT_ENGAGEMENT_WEEKS) -> PlanBundle:
    """Deterministic plan used when no LLM key is available.

    Returns the same shape the LLM would return, so callers downstream
    (Matcher Agent, future plan-screen frontend) can be developed and
    tested against a stable contract before the LLM path lands.
    """
    summary_hint = (synthesis_summary or "consulting engagement").strip()[:80]
    milestones = [
        Milestone(
            name="Discovery complete",
            target_week=1,
            success_criteria=(
                "Success metrics, stakeholders, and approval flow are written "
                "down and approved by the client sponsor."
            ),
        ),
        Milestone(
            name="Draft outputs complete",
            target_week=min(2, weeks),
            success_criteria=(
                "First versions of the client follow-up, internal brief, and "
                "weekly status update are generated and reviewed internally."
            ),
        ),
        Milestone(
            name="Final delivery handover",
            target_week=weeks,
            success_criteria=(
                "Client has signed off on the final report and the team has "
                "captured handover notes for the client owner."
            ),
        ),
    ]
    tasks = [
        Task(
            id="confirm-success-metrics",
            title="Confirm success metrics with the client sponsor",
            description=(
                f"Translate the implicit goals from the kickoff ({summary_hint}…) "
                "into measurable acceptance criteria and get explicit sponsor sign-off."
            ),
            effort="M",
            depends_on=[],
            target_milestone="Discovery complete",
        ),
        Task(
            id="map-stakeholders",
            title="Map stakeholders and approval flow",
            description=(
                "List decision makers, reviewers, and information consumers; "
                "agree who signs off the weekly status update and final report."
            ),
            effort="S",
            depends_on=[],
            target_milestone="Discovery complete",
        ),
        Task(
            id="draft-client-followup",
            title="Draft client follow-up email from the kickoff",
            description=(
                "Summarise decisions and open questions in a follow-up email "
                "draft the consultant can review before sending."
            ),
            effort="S",
            depends_on=["confirm-success-metrics", "map-stakeholders"],
            target_milestone="Draft outputs complete",
        ),
        Task(
            id="draft-internal-brief",
            title="Draft internal team brief",
            description=(
                "Produce a one-page internal brief that aligns the delivery "
                "team on scope, risks, and next-week actions."
            ),
            effort="S",
            depends_on=["confirm-success-metrics"],
            target_milestone="Draft outputs complete",
        ),
        Task(
            id="assemble-final-report",
            title="Assemble the final delivery report",
            description=(
                "Bring together synthesis, status updates, and outcomes into a "
                "client-ready report and circulate for internal review."
            ),
            effort="M",
            depends_on=["draft-client-followup", "draft-internal-brief"],
            target_milestone="Final delivery handover",
        ),
    ]
    return PlanBundle(milestones=milestones, tasks=tasks)


def _has_cycle(bundle: PlanBundle) -> bool:
    deps = {t.id: list(t.depends_on) for t in bundle.tasks}
    state: dict[str, int] = {}  # 1 = visiting, 2 = done

    def visit(node: str) -> bool:
        if state.get(node) == 1:
            return True
        if state.get(node) == 2:
            return False
        state[node] = 1
        if any(visit(d) for d in deps.get(node, [])):
            return True
        state[node] = 2
        return False

    return any(visit(t) for t in deps)


def validate_bundle(bundle: PlanBundle, engagement_weeks: int) -> PlanBundle:
    """Cross-field checks the schema cannot express. Raises ValueError."""
    milestone_names = {m.name for m in bundle.milestones}
    task_ids = {t.id for t in bundle.tasks}
    if len(task_ids) != len(bundle.tasks):
        raise ValueError("Task ids must be unique within a plan.")
    for milestone in bundle.milestones:
        if milestone.target_week > engagement_weeks:
            raise ValueError(
                f"Milestone '{milestone.name}' lands in week {milestone.target_week} "
                f"of a {engagement_weeks}-week engagement."
            )
    for task in bundle.tasks:
        if task.target_milestone not in milestone_names:
            raise ValueError(f"Task '{task.id}' targets unknown milestone '{task.target_milestone}'.")
        for dep in task.depends_on:
            if dep not in task_ids:
                raise ValueError(f"Task '{task.id}' depends on unknown task '{dep}'.")
    if _has_cycle(bundle):
        raise ValueError("Task dependencies contain a cycle.")
    return bundle


async def run(synthesis: SynthesisResult) -> PlanBundle:
    weeks = synthesis.engagement_weeks or DEFAULT_ENGAGEMENT_WEEKS
    if not llm.LLM_AVAILABLE:
        return fallback_bundle(synthesis.project_summary, weeks)

    user_prompt = (
        f"Engagement length: {weeks} weeks"
        f"{'' if synthesis.engagement_weeks else ' (not stated in the meeting; assumed)'}.\n\n"
        f"Project synthesis:\n{synthesis.model_dump_json(indent=2)}\n\n"
        "Produce the milestones and tasks now."
    )
    try:
        bundle = await llm.reason(system=SYSTEM_PROMPT, user=user_prompt, schema=PlanBundle)
        return validate_bundle(bundle, weeks)
    except Exception:
        logger.exception("Planner LLM call failed or returned an invalid plan; using fallback.")
        return fallback_bundle(synthesis.project_summary, weeks)
