"""Meeting runs: one background task per meeting, persisted event by event.

A run is started by ``start_run`` and keeps going whether or not a browser
is watching: closing the tab no longer cancels a pasted-transcript run, and
a reloaded page can re-attach to a running meeting or replay a finished one
from the database. Live runs take audio from ``/ws/audio/{id}``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from app import store
from app.models import AgentEvent, TeamMember, TranscriptDelta
from app.orchestrator import stream_run
from app.transcription import stream_transcribe

logger = logging.getLogger(__name__)

FINISHED_RUN_TTL_SECONDS = 120.0
MAX_QUEUED_FRAMES = 3000  # ~5 minutes of 100 ms frames

_END = ("__end__", b"")
_runs: dict[str, MeetingRun] = {}


class MeetingAlreadyExistsError(Exception):
    """The meeting id has already been used for a run."""


class MeetingRun:
    def __init__(
        self,
        meeting_id: str,
        mode: str,
        transcript: str = "",
        team: list[TeamMember] | None = None,
    ) -> None:
        self.meeting_id = meeting_id
        self.mode = mode  # "live" | "transcript"
        self.transcript = transcript
        self.team = team or []
        self.document_context: str | None = None
        self.history: list[AgentEvent] = []
        self.finished = False
        self._subscribers: list[asyncio.Queue[AgentEvent | None]] = []
        self._pcm_queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue(MAX_QUEUED_FRAMES)
        self._audio_ended = False
        self._frames = 0
        self._task: asyncio.Task[None] | None = None

    # --- events -----------------------------------------------------------

    async def emit(self, event: AgentEvent, *, persist: bool = True) -> None:
        if persist:
            self.history.append(event)
            try:
                await store.append_event(self.meeting_id, len(self.history), event)
            except Exception:
                logger.exception("Could not persist event for %s", self.meeting_id)
        for q in list(self._subscribers):
            q.put_nowait(event)

    def attach(self) -> tuple[list[AgentEvent], asyncio.Queue[AgentEvent | None]]:
        """Snapshot of past events plus a queue of future ones, with no gap.

        No ``await`` between the copy and the registration, so no event can
        land in neither.
        """
        queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        if self.finished:
            queue.put_nowait(None)
        else:
            self._subscribers.append(queue)
        return list(self.history), queue

    def detach(self, queue: asyncio.Queue[AgentEvent | None]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)

    # --- audio ------------------------------------------------------------

    async def push_pcm(self, source: str, pcm: bytes) -> None:
        if self.mode != "live" or self._audio_ended or self.finished:
            return
        try:
            self._pcm_queue.put_nowait((source, pcm))
        except asyncio.QueueFull:
            logger.warning("Audio backlog full for %s; dropping a frame.", self.meeting_id)
            return
        self._frames += 1
        if self._frames % 50 == 0:
            await self.emit(
                AgentEvent(
                    event="update",
                    source="audio",
                    message=f"Backend received {self._frames} audio frames.",
                    data={"pcm_frames": self._frames},
                ),
                persist=False,
            )

    async def end_audio(self) -> None:
        """No more audio will arrive; the pipeline finishes and drafts outputs."""
        if self._audio_ended:
            return
        self._audio_ended = True
        await self._pcm_queue.put(_END)

    async def _frames_iter(self) -> AsyncIterator[tuple[str, bytes]]:
        while True:
            item = await self._pcm_queue.get()
            if item == _END:
                return
            yield item

    async def _live_deltas(self) -> AsyncIterator[TranscriptDelta]:
        async for seg in stream_transcribe(self._frames_iter()):
            await self.emit(
                AgentEvent(
                    event="transcript",
                    source="transcription",
                    message=seg.text,
                    data={
                        "speaker": seg.speaker,
                        "text": seg.text,
                        "start": seg.start_seconds,
                        "end": seg.end_seconds,
                    },
                )
            )
            yield TranscriptDelta(
                text=seg.text,
                source=seg.speaker,  # type: ignore[arg-type]
                start_seconds=seg.start_seconds,
                end_seconds=seg.end_seconds,
            )

    # --- lifecycle --------------------------------------------------------

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        terminal = False
        try:
            if self.mode == "live":
                source: str | AsyncIterator[TranscriptDelta] = self._live_deltas()
                started = AgentEvent(event="update", source="orchestrator", message="Live run started.")
                await self.emit(started)
            else:
                source = self.transcript
                if self.transcript.strip():
                    await self.emit(
                        AgentEvent(
                            event="transcript",
                            source="paste",
                            message="Pasted transcript.",
                            data={"speaker": "unknown", "text": self.transcript, "start": 0, "end": 0},
                        )
                    )
            async for event in stream_run(
                meeting_id=self.meeting_id,
                transcript_source=source,
                document_context=self.document_context,
                team=self.team,
            ):
                terminal = terminal or event.event in ("done", "error")
                await self.emit(event)
        except asyncio.CancelledError:
            await store.set_status(self.meeting_id, "interrupted")
            raise
        except Exception:
            logger.exception("Run failed for meeting %s", self.meeting_id)
            if not terminal:
                await self.emit(AgentEvent(event="error", source="orchestrator", message="Run failed."))
        finally:
            self.finished = True
            for q in list(self._subscribers):
                q.put_nowait(None)
            self._subscribers.clear()
            asyncio.get_running_loop().call_later(FINISHED_RUN_TTL_SECONDS, _drop_run, self.meeting_id, self)

    async def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass


def _drop_run(meeting_id: str, run: MeetingRun) -> None:
    if _runs.get(meeting_id) is run:
        del _runs[meeting_id]


def forget(meeting_id: str) -> None:
    """Drop a finished run from memory (after its meeting is deleted)."""
    run = _runs.get(meeting_id)
    if run is not None and run.finished:
        del _runs[meeting_id]


def get_run(meeting_id: str) -> MeetingRun | None:
    """The run for ``meeting_id`` if it is in memory (running or just finished)."""
    return _runs.get(meeting_id)


async def wait_for_run(meeting_id: str, wait_seconds: float = 5.0) -> MeetingRun | None:
    """Wait briefly for a run to appear (the audio socket can beat the start call)."""
    deadline = asyncio.get_running_loop().time() + wait_seconds
    while True:
        run = _runs.get(meeting_id)
        if run is not None or asyncio.get_running_loop().time() >= deadline:
            return run
        await asyncio.sleep(0.05)


async def start_run(
    meeting_id: str,
    mode: str,
    transcript: str = "",
    team: list[TeamMember] | None = None,
) -> MeetingRun:
    """Start a run, or return the one already running for this id.

    Raises ``MeetingAlreadyExistsError`` if the id was used by an earlier run.
    """
    existing = _runs.get(meeting_id)
    if existing is not None and not existing.finished:
        return existing
    if existing is not None or await store.get_meeting(meeting_id) is not None:
        raise MeetingAlreadyExistsError(meeting_id)
    if meeting_id in _runs:  # another request won the race during the await
        return _runs[meeting_id]

    run = MeetingRun(meeting_id, mode, transcript, team)
    _runs[meeting_id] = run
    try:
        run.document_context = await store.document_text(meeting_id)
        await store.create_meeting(meeting_id, mode, [m.model_dump() for m in run.team])
    except Exception:
        del _runs[meeting_id]
        raise
    run.start()
    return run


async def shutdown() -> None:
    for run in list(_runs.values()):
        await run.cancel()
