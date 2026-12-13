"""Per-meeting live session: audio in, orchestrator events out.

A hub lives for one live run. When the run finishes it is removed from the
registry after a short grace period, so a new run with the same id starts
clean and finished meetings do not pile up in memory forever.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from app.models import AgentEvent, TeamMember, TranscriptDelta
from app.orchestrator import stream_run
from app.transcription import stream_transcribe

logger = logging.getLogger(__name__)

FINISHED_HUB_TTL_SECONDS = 120.0
MAX_QUEUED_FRAMES = 3000  # ~5 minutes of 100 ms frames per hub

_END = ("__end__", b"")
_hubs: dict[str, MeetingHub] = {}


class MeetingHub:
    def __init__(self, meeting_id: str) -> None:
        self.meeting_id = meeting_id
        self.document_context: str | None = None
        self.team: list[TeamMember] = []
        self._pcm_queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue(MAX_QUEUED_FRAMES)
        self._subscribers: list[asyncio.Queue[AgentEvent | None]] = []
        self._task: asyncio.Task[None] | None = None
        self._audio_ended = False
        self._frames = 0
        self.finished = False

    # --- audio ------------------------------------------------------------

    async def push_pcm(self, source: str, pcm: bytes) -> None:
        if self._audio_ended or self.finished:
            return
        try:
            self._pcm_queue.put_nowait((source, pcm))
        except asyncio.QueueFull:
            logger.warning("Audio backlog full for %s; dropping a frame.", self.meeting_id)
            return
        self._frames += 1
        if self._frames % 50 == 0:
            await self._broadcast(
                AgentEvent(
                    event="update",
                    source="audio",
                    message=f"Backend received {self._frames} audio frames.",
                    data={"pcm_frames": self._frames},
                )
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

    async def _deltas(self) -> AsyncIterator[TranscriptDelta]:
        async for seg in stream_transcribe(self._frames_iter()):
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
            yield TranscriptDelta(
                text=seg.text,
                source=seg.speaker,  # type: ignore[arg-type]
                start_seconds=seg.start_seconds,
                end_seconds=seg.end_seconds,
            )

    # --- events -----------------------------------------------------------

    def attach_subscriber(self) -> asyncio.Queue[AgentEvent | None]:
        queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        self._subscribers.append(queue)
        return queue

    def detach_subscriber(self, queue: asyncio.Queue[AgentEvent | None]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)

    async def _broadcast(self, event: AgentEvent | None) -> None:
        for q in list(self._subscribers):
            await q.put(event)

    # --- lifecycle --------------------------------------------------------

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        await self._broadcast(AgentEvent(event="update", source="orchestrator", message="Live run started."))
        try:
            async for event in stream_run(
                meeting_id=self.meeting_id,
                transcript_source=self._deltas(),
                document_context=self.document_context,
                team=self.team,
            ):
                await self._broadcast(event)
        except Exception:
            logger.exception("Live run failed for meeting %s", self.meeting_id)
            await self._broadcast(
                AgentEvent(event="error", source="orchestrator", message="Live run failed.")
            )
        finally:
            self.finished = True
            await self._broadcast(None)
            asyncio.get_running_loop().call_later(FINISHED_HUB_TTL_SECONDS, _drop_hub, self.meeting_id, self)


def _drop_hub(meeting_id: str, hub: MeetingHub) -> None:
    if _hubs.get(meeting_id) is hub:
        del _hubs[meeting_id]


def get_hub(meeting_id: str) -> MeetingHub:
    """The live hub for ``meeting_id``, creating a fresh one if none is running."""
    hub = _hubs.get(meeting_id)
    if hub is None or hub.finished:
        hub = MeetingHub(meeting_id)
        _hubs[meeting_id] = hub
    return hub


def existing_hub(meeting_id: str) -> MeetingHub | None:
    return _hubs.get(meeting_id)


# Documents uploaded before a run starts are kept here, keyed by meeting.
_documents: dict[str, str] = {}


MAX_DOCUMENT_MEETINGS = 200


def set_document(meeting_id: str, text: str) -> None:
    previous = _documents.pop(meeting_id, None)
    _documents[meeting_id] = f"{previous}\n\n{text}" if previous else text
    while len(_documents) > MAX_DOCUMENT_MEETINGS:
        _documents.pop(next(iter(_documents)))


def get_document(meeting_id: str) -> str | None:
    return _documents.get(meeting_id)
