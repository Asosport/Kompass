from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from app.models import AgentEvent, TranscriptDelta
from app.orchestrator import stream_run
from app.transcription import stream_transcribe

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_hubs: dict[str, MeetingHub] = {}


class MeetingHub:
    """Per-meeting coordinator: audio in, orchestrator events out."""

    def __init__(self, meeting_id: str) -> None:
        self.meeting_id = meeting_id
        self._pcm_queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue()
        self._event_queues: list[asyncio.Queue[AgentEvent | None]] = []
        self._orchestrator_task: asyncio.Task[None] | None = None
        self._document_context: str | None = None
        self._pcm_frame_count = 0
        self._lock = asyncio.Lock()

    def set_document_context(self, text: str) -> None:
        self._document_context = text

    @property
    def document_context(self) -> str | None:
        return self._document_context

    async def push_pcm(self, source: str, pcm: bytes) -> None:
        self._pcm_frame_count += 1
        await self._pcm_queue.put((source, pcm))
        if self._pcm_frame_count % 40 == 0:
            await self._broadcast(
                AgentEvent(
                    event="update",
                    source="audio",
                    message=f"Backend received {self._pcm_frame_count} audio frames.",
                    data={"pcm_frames": self._pcm_frame_count},
                )
            )

    def attach_subscriber(self) -> asyncio.Queue[AgentEvent | None]:
        """Register an SSE listener before starting the orchestrator (avoids lost events)."""
        queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        self._event_queues.append(queue)
        return queue

    def detach_subscriber(self, queue: asyncio.Queue[AgentEvent | None]) -> None:
        if queue in self._event_queues:
            self._event_queues.remove(queue)

    async def subscribe_events(self) -> AsyncIterator[AgentEvent]:
        queue = self.attach_subscriber()
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield event
        finally:
            self.detach_subscriber(queue)

    async def _broadcast(self, event: AgentEvent) -> None:
        for q in list(self._event_queues):
            await q.put(event)

    async def _signal_done(self) -> None:
        for q in list(self._event_queues):
            await q.put(None)

    async def start_orchestrator(self) -> None:
        async with self._lock:
            if self._orchestrator_task is not None and not self._orchestrator_task.done():
                return
            self._orchestrator_task = asyncio.create_task(self._run_orchestrator())

    async def end_pcm_stream(self) -> None:
        """Signal that no more audio will arrive."""
        await self._pcm_queue.put(("__end__", b""))

    async def _pcm_chunk_iterator(self) -> AsyncIterator[tuple[str, bytes]]:
        while True:
            source, pcm = await self._pcm_queue.get()
            if source == "__end__":
                break
            yield source, pcm

    async def _delta_iterator(self) -> AsyncIterator[TranscriptDelta]:
        async for source, text, start, end in self._segment_iterator():
            yield TranscriptDelta(
                text=text,
                source=source,  # type: ignore[arg-type]
                start_seconds=start,
                end_seconds=end,
            )

    async def _segment_iterator(self) -> AsyncIterator[tuple[str, str, float, float]]:
        async for seg in stream_transcribe(self._pcm_chunk_iterator()):
            yield seg.speaker, seg.text, seg.start_seconds, seg.end_seconds
            await self._broadcast(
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

    async def _run_orchestrator(self) -> None:
        await self._broadcast(
            AgentEvent(
                event="update",
                source="orchestrator",
                message="Live run started — speak into the mic (first transcript in ~2 seconds).",
            )
        )
        try:
            async for event in stream_run(
                meeting_id=self.meeting_id,
                transcript_source=self._delta_iterator(),
                document_context=self._document_context,
            ):
                await self._broadcast(event)
        except Exception:
            logger.exception("Orchestrator failed for meeting %s", self.meeting_id)
            await self._broadcast(
                AgentEvent(
                    event="update",
                    source="orchestrator",
                    message="Orchestrator encountered an error.",
                )
            )
        finally:
            await self._signal_done()

    async def end_live_session(self) -> None:
        """Stop accepting audio and let the orchestrator finish the pipeline."""
        await self.end_pcm_stream()

    async def finish(self) -> None:
        """Force-cancel a live session (hard stop)."""
        if self._orchestrator_task and not self._orchestrator_task.done():
            self._orchestrator_task.cancel()
            try:
                await self._orchestrator_task
            except asyncio.CancelledError:
                pass
        await self._signal_done()


def get_hub(meeting_id: str) -> MeetingHub:
    if meeting_id not in _hubs:
        _hubs[meeting_id] = MeetingHub(meeting_id)
    return _hubs[meeting_id]
