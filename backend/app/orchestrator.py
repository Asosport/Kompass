"""Orchestrator coordinating the Kompass agent pipeline."""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from time import monotonic
from typing import Union

from app.agents import clarifier, communicator, listener, matcher, planner, status, synthesizer
from app.dedup import QuestionDedup
from app.models import AgentEvent, ListenerContext, TranscriptDelta

CLARIFY_DEBOUNCE_SECONDS: float = 18.0
CLARIFY_TOKEN_THRESHOLD: int = 400

TranscriptSource = Union[str, AsyncIterator[TranscriptDelta]]


def _make_event(
    source: str,
    message: str,
    event: str = "update",
    data: dict | None = None,
) -> AgentEvent:
    return AgentEvent(
        event=event,
        source=source,
        message=message,
        timestamp=datetime.now(timezone.utc),
        data=data,
    )


async def _as_delta_stream(source: TranscriptSource) -> AsyncIterator[TranscriptDelta]:
    if isinstance(source, str):
        yield TranscriptDelta(text=source or "(empty transcript)", source="unknown")
        return
    async for delta in source:
        yield delta


def _approx_tokens(text: str) -> int:
    return len(text.split())


def _listener_dict(ctx: ListenerContext | dict) -> dict:
    if isinstance(ctx, dict):
        return ctx
    return ctx.model_dump()


async def _run_clarifier_round(
    listener_context: dict,
    dedup: QuestionDedup,
) -> AsyncIterator[AgentEvent]:
    yield _make_event("listener", "Listener summarised rolling transcript.")

    items = await clarifier.run(listener_context)
    emitted = 0
    for item in items:
        if not await dedup.is_novel(item.question):
            continue
        yield AgentEvent(
            event="clarification",
            source="clarifier",
            message=item.question,
            timestamp=datetime.now(timezone.utc),
            data={
                "priority": item.priority,
                "question": item.question,
                "rationale": item.rationale,
            },
        )
        emitted += 1
    yield _make_event(
        "clarifier",
        f"Clarifier round emitted {emitted} new questions ({len(items) - emitted} deduped).",
    )


def _parse_email_subject_body(email_text: str) -> tuple[str, str]:
    lines = email_text.strip().splitlines()
    subject = "Follow-up"
    body_lines = lines
    if lines and lines[0].lower().startswith("subject:"):
        subject = lines[0].split(":", 1)[1].strip()
        body_lines = lines[1:]
    body = "\n".join(body_lines).strip()
    return subject, body


async def stream_run(
    meeting_id: str,
    transcript_source: TranscriptSource,
    document_context: str | None = None,
) -> AsyncIterator[AgentEvent]:
    yield _make_event("orchestrator", f"Starting run for meeting '{meeting_id}'.")

    dedup = QuestionDedup()
    buffer_parts: list[str] = []
    tokens_since_last_clarify = 0
    last_clarify_at = monotonic()
    rounds = 0
    is_streaming = not isinstance(transcript_source, str)
    rolling_ctx = ListenerContext()
    if document_context:
        rolling_ctx.document_context = document_context

    async for delta in _as_delta_stream(transcript_source):
        if is_streaming:
            from app.models import SegmentRecord

            rolling_ctx.segments.append(
                SegmentRecord(
                    speaker=delta.source,
                    text=delta.text,
                    start=delta.start_seconds,
                    end=delta.end_seconds,
                )
            )
            rolling_ctx.full_text += f"\n[{delta.source}] {delta.text}"
            rolling_ctx.word_count = len(rolling_ctx.full_text.split())
            rolling_ctx.token_estimate = rolling_ctx.word_count * 4 // 3
            if delta.source not in rolling_ctx.speakers:
                rolling_ctx.speakers.append(delta.source)

        buffer_parts.append(delta.text)
        tokens_since_last_clarify += _approx_tokens(delta.text)
        elapsed = monotonic() - last_clarify_at

        if is_streaming and (
            tokens_since_last_clarify >= CLARIFY_TOKEN_THRESHOLD
            or elapsed >= CLARIFY_DEBOUNCE_SECONDS
        ):
            if is_streaming:
                ctx_dict = _listener_dict(rolling_ctx)
            else:
                ctx_dict = await listener.run(" ".join(buffer_parts), meeting_id=meeting_id)
            async for event in _run_clarifier_round(ctx_dict, dedup):
                yield event
            rounds += 1
            tokens_since_last_clarify = 0
            last_clarify_at = monotonic()

    if rounds == 0 or tokens_since_last_clarify > 0:
        transcript_so_far = " ".join(buffer_parts) or "(no transcript captured)"
        if is_streaming:
            ctx_dict = _listener_dict(rolling_ctx)
        else:
            ctx_dict = await listener.run(transcript_so_far, meeting_id=meeting_id)
        async for event in _run_clarifier_round(ctx_dict, dedup):
            yield event
        rounds += 1

    transcript_final = " ".join(buffer_parts) or "(no transcript captured)"
    if is_streaming:
        listener_context = _listener_dict(rolling_ctx)
        if not listener_context.get("full_text"):
            listener_context["full_text"] = transcript_final
    else:
        listener_context = await listener.run(transcript_final, meeting_id=meeting_id)

    yield _make_event("orchestrator", "Generating project synthesis…")
    synthesis = await synthesizer.run(listener_context)
    yield _make_event(
        "synthesizer",
        "Project synthesis complete.",
        event="synthesis",
        data=synthesis if isinstance(synthesis, dict) else {"raw": str(synthesis)},
    )

    yield _make_event("orchestrator", "Drafting client email and internal brief…")
    communications = await communicator.run(synthesis, meeting_id=meeting_id)
    email_text = communications.get("client_followup_email", "")
    subject, body = _parse_email_subject_body(email_text)
    if communications.get("email_subject"):
        subject = str(communications["email_subject"])
    if communications.get("email_body"):
        body = str(communications["email_body"])
    yield _make_event(
        "communicator",
        "Client follow-up email drafted.",
        event="draft_email",
        data={
            "subject": subject,
            "body": body,
            "eml_filename": communications.get("eml_filename", "client_followup.eml"),
            "eml_base64": communications.get("eml_base64", ""),
        },
    )
    yield _make_event(
        "communicator",
        "Internal brief drafted.",
        event="draft_brief",
        data={"text": communications.get("internal_brief", "")},
    )

    yield _make_event("orchestrator", "Building plan and milestones…")
    plan = await planner.run(synthesis)
    if hasattr(plan, "model_dump"):
        plan_payload = plan.model_dump()
    else:
        plan_payload = plan
    yield _make_event(
        "planner",
        "Plan and milestones generated.",
        event="plan",
        data=plan_payload,
    )

    yield _make_event("orchestrator", "Assigning tasks to team roles…")
    assignments = await matcher.run(plan_payload)
    yield _make_event(
        "matcher",
        "Tasks assigned to team roles.",
        event="assignments",
        data=assignments,
    )

    yield _make_event("orchestrator", "Writing weekly status update…")
    weekly_status = await status.run(
        {
            "synthesis": synthesis,
            "communications": communications,
            "plan": plan_payload,
            "assignments": assignments,
        }
    )
    status_data = weekly_status.get("weekly_status", {})
    docx_hex = weekly_status.get("docx_bytes", "")
    docx_b64 = base64.b64encode(bytes.fromhex(docx_hex)).decode("ascii") if docx_hex else ""
    if isinstance(status_data, dict):
        status_payload = {**status_data, "docx_base64": docx_b64}
    else:
        status_payload = {"headline": str(status_data), "docx_base64": docx_b64}
    yield _make_event(
        "status",
        "Weekly status update drafted.",
        event="status",
        data=status_payload,
    )

    yield _make_event(
        "orchestrator",
        f"Run complete ({rounds} clarifier round(s), {len(dedup)} unique questions).",
        event="done",
        data={"meeting_id": meeting_id},
    )
