"""Planner Agent — milestones and tasks for a 4-week consulting engagement.

Mirrors the structure of ``clarifier.py``:

- A tight system prompt that bans generic boilerplate and pins the scale
  expected of a Kompass plan (a handful of milestones, a dozen tasks).
- A Pydantic schema (:class:`app.models.PlanBundle`) that the LLM emits
  via the structured-output tool registered in ``app.llm``.
- A deterministic fallback that returns a valid ``PlanBundle`` without
  needing an API key, so CI and unkeyed dev machines keep working.

The fallback also serves as the canonical reference for what a "valid"
plan looks like — dependencies all resolve, milestones referenced by
tasks all exist, and effort sizes are within the {S, M, L} alphabet.
"""

from __future__ import annotations

import logging
import warnings

from app import llm
from app.models import Milestone, PlanBundle, Task

logger = logging.getLogger(__name__)

_FALLBACK_WARNING_EMITTED = False

SYSTEM_PROMPT = """You are a senior delivery lead planning a 4-week consulting engagement.

You are given a project synthesis (summary + risks + meeting context). \
Produce milestones and tasks that close the engagement on time.

Hard rules:
- Output via the emit_structured_output tool. Never return free text.
- 2 to 4 milestones. Each one must be a verifiable outcome, not a phase \
name ("Discovery complete" is good; "Discovery" is not).
- 3 to 12 top-level tasks. Each task is something one person can finish; \
if a task feels like it needs three people across a week, split it.
- Task ids are short kebab-case slugs (e.g. 'confirm-stakeholders'). \
Slugs must be unique inside this plan.
- 'effort' uses S / M / L: S under half a day, M up to two days, L more \
than two days. Prefer S/M; mark L only when the work genuinely cannot \
be split further yet.
- 'depends_on' references other task slugs in this same plan. Never a \
slug that does not exist. Never circular.
- 'target_milestone' must match the name of one of the milestones you \
emit in this same plan.
- Reject filler tasks like 'Set up project management' or 'Hold kickoff'. \
Every task must move a milestone forward.
"""


def _fallback_bundle(synthesis_summary: str) -> PlanBundle:
    """Deterministic plan used when no LLM key is available.

    Returns the same shape the LLM would return, so callers downstream
    (Matcher Agent, future plan-screen frontend) can be developed and
    tested against a stable contract before the LLM path lands.
    """
    summary_hint = (synthesis_summary or "consulting engagement").strip()[:80]
    milestones = [
        Milestone(
            name="Discovery complete",
            target_week="Week 19",
            success_criteria=(
                "Success metrics, stakeholders, and approval flow are written "
                "down and approved by the client sponsor."
            ),
        ),
        Milestone(
            name="Draft outputs complete",
            target_week="Week 20",
            success_criteria=(
                "First versions of the client follow-up, internal brief, and "
                "weekly status update are generated and reviewed internally."
            ),
        ),
        Milestone(
            name="Final delivery handover",
            target_week="Week 21",
            success_criteria=(
                "Client has signed off on the final report and the team has "
                "captured handover notes for the post-internship owner."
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


def _warn_fallback_once() -> None:
    global _FALLBACK_WARNING_EMITTED
    if _FALLBACK_WARNING_EMITTED:
        return
    _FALLBACK_WARNING_EMITTED = True
    warnings.warn(
        "ANTHROPIC_API_KEY is not set; Planner is returning a stub plan. "
        "Set the key in backend/.env to enable real planning.",
        RuntimeWarning,
        stacklevel=2,
    )


def _validate_bundle(bundle: PlanBundle) -> PlanBundle:
    """Apply the cross-field checks the LLM is told about in the prompt.

    Pydantic already enforces type-level constraints; this layer catches
    the things only a human reviewer would otherwise notice: dangling
    dependencies, milestone references that point nowhere, slug clashes.
    Raises ``ValueError`` on any violation so the caller can fall back.
    """
    milestone_names = {m.name for m in bundle.milestones}
    task_ids = {t.id for t in bundle.tasks}
    if len(task_ids) != len(bundle.tasks):
        raise ValueError("Task ids must be unique within a PlanBundle.")
    for task in bundle.tasks:
        if task.target_milestone not in milestone_names:
            raise ValueError(
                f"Task '{task.id}' targets unknown milestone '{task.target_milestone}'."
            )
        for dep in task.depends_on:
            if dep not in task_ids:
                raise ValueError(
                    f"Task '{task.id}' depends on unknown task id '{dep}'."
                )
            if dep == task.id:
                raise ValueError(f"Task '{task.id}' depends on itself.")
    return bundle


async def run(synthesis: dict) -> PlanBundle:
    """Generate milestones and tasks for the engagement.

    ``synthesis`` is the output of the Synthesizer Agent. Today that is a
    dict with ``project_summary`` and ``risks`` keys (see
    ``app.agents.synthesizer``). Anything additional is passed through to
    the LLM in the user prompt.
    """
    summary = str(synthesis.get("project_summary", ""))
    risks = synthesis.get("risks", []) or []
    risks_block = "\n".join(f"- {risk}" for risk in risks) or "- (none surfaced yet)"

    if not llm.LLM_AVAILABLE:
        _warn_fallback_once()
        return _fallback_bundle(summary)

    user_prompt = (
        "Project synthesis from earlier agents:\n\n"
        f"Summary:\n{summary or '(not yet provided)'}\n\n"
        f"Risks:\n{risks_block}\n\n"
        "Produce the milestones and tasks now."
    )

    try:
        bundle = await llm.reason(
            system=SYSTEM_PROMPT,
            user=user_prompt,
            schema=PlanBundle,
            max_tokens=4096,
        )
        return _validate_bundle(bundle)
    except Exception:
        logger.exception("Planner LLM call failed or returned an invalid plan; using fallback.")
        return _fallback_bundle(summary)
