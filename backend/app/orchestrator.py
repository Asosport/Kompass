"""Orchestrator: live clarification rounds, then the post-meeting pipeline.

Live phase
    Transcript deltas are consumed continuously. Clarifier rounds run as a
    background task, so a slow LLM call never stalls transcription. At most
    one round runs at a time; a round is due after enough new words or after
    the debounce interval, whichever comes first.

Post-meeting phase
    synthesis -> (communicator || planner) -> matcher -> status.
    The communicator and planner only depend on the synthesis, so they run
    concurrently.

Every agent has its own deterministic fallback, so one failing call
degrades that artifact instead of killing the run.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from time import monotonic

from app import documents, llm
from app.agents import clarifier, communicator, matcher, planner, status, synthesizer
from app.dedup import QuestionDedup
from app.models import AgentEvent, ListenerContext, TeamMember, TranscriptDelta

logger = logging.getLogger(__name__)

CLARIFY_DEBOUNCE_SECONDS: float = 20.0
CLARIFY_WORD_THRESHOLD: int = 150
CLARIFY_WINDOW_WORDS: int = clarifier.WINDOW_WORDS

TranscriptSource = str | AsyncIterator[TranscriptDelta]


def _event(source: str, message: str, event: str = "update", data: dict | None = None) -> AgentEvent:
    return AgentEvent(event=event, source=source, message=message, data=data)


async def _as_deltas(source: TranscriptSource) -> AsyncIterator[TranscriptDelta]:
    if isinstance(source, str):
        if source.strip():
            yield TranscriptDelta(text=source.strip(), source="unknown")
        return
    async for delta in source:
        yield delta


class _ClarifyLoop:
    """Runs clarifier rounds in the background and tracks what was asked."""

    def __init__(self, meeting_id: str, ctx: ListenerContext, emit: asyncio.Queue) -> None:
        self.meeting_id = meeting_id
        self.ctx = ctx
        self.emit = emit
        self.dedup = QuestionDedup()
        self.rounds = 0
        self.words_at_last_round = 0
        self.last_round_at = monotonic()
        self.task: asyncio.Task[None] | None = None

    @property
    def new_words(self) -> int:
        return self.ctx.word_count - self.words_at_last_round

    def due(self) -> bool:
        if self.task is not None and not self.task.done():
            return False
        if self.new_words <= 0:
            return False
        return (
            self.new_words >= CLARIFY_WORD_THRESHOLD
            or monotonic() - self.last_round_at >= CLARIFY_DEBOUNCE_SECONDS
        )

    def start_round(self) -> None:
        self.words_at_last_round = self.ctx.word_count
        self.last_round_at = monotonic()
        self.task = asyncio.create_task(self._round(self.ctx.recent_text(CLARIFY_WINDOW_WORDS)))

    async def finish(self) -> None:
        """Wait for a running round, then run a final one if text is unseen."""
        if self.task is not None:
            await self.task
        if self.new_words > 0 or self.rounds == 0:
            self.start_round()
            await self.task  # type: ignore[misc]

    async def _round(self, recent_text: str) -> None:
        try:
            doc = await documents.context_for(self.meeting_id, self.ctx.document_context, recent_text)
            items = await clarifier.run(
                {
                    "recent_text": recent_text,
                    "word_count": self.ctx.word_count,
                    "document_context": doc,
                    "asked_questions": self.dedup.questions,
                }
            )
            emitted = 0
            for item in items:
                if not await asyncio.to_thread(self.dedup.is_novel, item.question):
                    continue
                await self.emit.put(
                    _event(
                        "clarifier",
                        item.question,
                        event="clarification",
                        data=item.model_dump(),
                    )
                )
                emitted += 1
            self.rounds += 1
            await self.emit.put(
                _event(
                    "clarifier",
                    f"Clarifier round {self.rounds}: {emitted} new question(s) "
                    f"({len(items) - emitted} duplicate).",
                )
            )
        except Exception:
            logger.exception("Clarifier round failed for meeting %s", self.meeting_id)
            await self.emit.put(_event("clarifier", "Clarifier round failed; will retry."))


async def _post_meeting(
    meeting_id: str,
    ctx: ListenerContext,
    team: list[TeamMember],
    emit: asyncio.Queue,
) -> None:
    transcript = ctx.full_text
    doc = await documents.context_for(meeting_id, ctx.document_context, transcript[-6000:])

    await emit.put(_event("orchestrator", "Generating project synthesis…"))
    synthesis = await synthesizer.run(transcript, doc)
    await emit.put(_event("synthesizer", "Project synthesis complete.", "synthesis", synthesis.model_dump()))

    await emit.put(_event("orchestrator", "Drafting communications and building the plan…"))
    drafts, plan = await asyncio.gather(communicator.run(synthesis), planner.run(synthesis))
    await emit.put(
        _event(
            "communicator",
            "Client follow-up email drafted.",
            "draft_email",
            communicator.to_event_payload(drafts, meeting_id),
        )
    )
    await emit.put(
        _event("communicator", "Internal brief drafted.", "draft_brief", {"text": drafts.internal_brief})
    )
    await emit.put(_event("planner", "Plan and milestones generated.", "plan", plan.model_dump()))

    await emit.put(_event("orchestrator", "Assigning tasks…"))
    assignments = await matcher.run(plan, team)
    await emit.put(_event("matcher", "Tasks assigned.", "assignments", assignments))

    await emit.put(_event("orchestrator", "Writing status update…"))
    status_payload = await status.run(
        {
            "synthesis": synthesis.model_dump(),
            "plan": plan.model_dump(),
            "assignments": assignments["assignments"],
        }
    )
    await emit.put(_event("status", "Status update drafted.", "status", status_payload))


async def stream_run(
    meeting_id: str,
    transcript_source: TranscriptSource,
    document_context: str | None = None,
    team: list[TeamMember] | None = None,
) -> AsyncIterator[AgentEvent]:
    """Run a meeting end to end, yielding events as they happen."""
    emit: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
    ctx = ListenerContext(document_context=document_context)
    loop = _ClarifyLoop(meeting_id, ctx, emit)

    async def pump() -> None:
        failures = llm.track_failures()  # inherited by the clarifier tasks pump starts
        try:
            await emit.put(_event("orchestrator", f"Starting run for meeting '{meeting_id}'."))
            if not llm.LLM_AVAILABLE:
                await emit.put(
                    _event(
                        "orchestrator",
                        "No ANTHROPIC_API_KEY is set, so every result in this meeting is placeholder "
                        "text, not Claude.",
                        "warning",
                    )
                )
            async for delta in _as_deltas(transcript_source):
                ctx.add(delta)
                if loop.due():
                    loop.start_round()
            await loop.finish()

            if ctx.word_count == 0:
                await emit.put(_event("orchestrator", "No transcript captured; skipping drafts and plan."))
            else:
                await _post_meeting(meeting_id, ctx, team or [], emit)

            if failures:
                await emit.put(
                    _event(
                        "orchestrator",
                        "Some Claude calls failed, so parts of this meeting use placeholder text. "
                        + " ".join(failures[:3]),
                        "warning",
                        {"failures": failures},
                    )
                )
            await emit.put(
                _event(
                    "orchestrator",
                    f"Run complete ({loop.rounds} clarifier round(s), {len(loop.dedup)} unique questions).",
                    "done",
                    {"meeting_id": meeting_id},
                )
            )
        except Exception:
            logger.exception("Orchestrator failed for meeting %s", meeting_id)
            await emit.put(
                _event(
                    "orchestrator",
                    "Run failed; check the backend logs. Partial results may be missing.",
                    "error",
                )
            )
        finally:
            if loop.task is not None and not loop.task.done():
                loop.task.cancel()
            await emit.put(None)

    pump_task = asyncio.create_task(pump())
    try:
        while (item := await emit.get()) is not None:
            yield item
    finally:
        if not pump_task.done():
            pump_task.cancel()
