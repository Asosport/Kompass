from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import meeting_hub, store
from app.audio_util import pcm16_to_frames, wav_file_to_pcm16_mono_16k
from app.models import AgentEvent, TeamMember
from app.routes.ids import check_meeting_id
from app.sse import KEEPALIVE, encode_sse
from app.vectorstore import get_vector_store

logger = logging.getLogger(__name__)

router = APIRouter(tags=["meetings"])

_DEMO_WAV = Path(__file__).resolve().parents[2] / "data" / "sample_audio" / "demo_speech.wav"
MAX_TRANSCRIPT_CHARS = 400_000
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class StreamRequest(BaseModel):
    transcript: str = Field(default="", max_length=MAX_TRANSCRIPT_CHARS)
    live: bool = False
    team: list[TeamMember] = Field(default_factory=list, max_length=30)


async def _sse(history: Iterable[AgentEvent], queue: asyncio.Queue | None, run=None) -> AsyncIterator[str]:
    """Replay ``history`` then follow ``queue`` until the run ends."""
    try:
        for event in history:
            yield encode_sse(event)
        if queue is None:
            return
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15.0)
            except TimeoutError:
                yield KEEPALIVE
                continue
            if event is None:
                return
            yield encode_sse(event)
    finally:
        if run is not None and queue is not None:
            run.detach(queue)


def _attach(run: meeting_hub.MeetingRun) -> StreamingResponse:
    history, queue = run.attach()
    return StreamingResponse(_sse(history, queue, run), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/api/meetings/{meeting_id}/stream")
async def start_meeting(meeting_id: str, body: StreamRequest) -> StreamingResponse:
    """Start a run and stream its events as SSE.

    ``live=false`` processes the pasted transcript; ``live=true`` takes audio
    from ``/ws/audio/{meeting_id}``. The run continues in the background if
    the client disconnects; ``GET .../stream`` re-attaches.
    """
    check_meeting_id(meeting_id)
    if not body.live and not body.transcript.strip():
        raise HTTPException(status_code=422, detail="Paste a transcript or start a live meeting.")
    try:
        run = await meeting_hub.start_run(
            meeting_id,
            mode="live" if body.live else "transcript",
            transcript=body.transcript,
            team=body.team,
        )
    except meeting_hub.MeetingAlreadyExistsError as exc:
        raise HTTPException(
            status_code=409, detail="This meeting already ran. Start a new meeting to run again."
        ) from exc
    return _attach(run)


@router.get("/api/meetings/{meeting_id}/stream")
async def follow_meeting(meeting_id: str) -> StreamingResponse:
    """Replay a meeting's events, then follow it live if it is still running."""
    check_meeting_id(meeting_id)
    run = meeting_hub.get_run(meeting_id)
    if run is not None:
        return _attach(run)
    if await store.get_meeting(meeting_id) is None:
        raise HTTPException(status_code=404, detail="Unknown meeting.")
    history = await store.events(meeting_id)
    return StreamingResponse(_sse(history, None), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/api/meetings")
async def list_meetings() -> list[dict]:
    return await store.list_meetings()


@router.get("/api/meetings/{meeting_id}")
async def get_meeting(meeting_id: str) -> dict:
    check_meeting_id(meeting_id)
    meeting = await store.get_meeting(meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Unknown meeting.")
    return meeting


@router.delete("/api/meetings/{meeting_id}")
async def delete_meeting(meeting_id: str) -> dict:
    check_meeting_id(meeting_id)
    run = meeting_hub.get_run(meeting_id)
    if run is not None and not run.finished:
        raise HTTPException(status_code=409, detail="Meeting is still running.")
    meeting_hub.forget(meeting_id)
    deleted = await store.delete_meeting(meeting_id)
    await (await get_vector_store()).delete_meeting(meeting_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Unknown meeting.")
    return {"deleted": meeting_id}


@router.post("/api/meetings/{meeting_id}/live/stop")
async def live_stop(meeting_id: str) -> dict:
    """End audio ingestion; the live run then drafts its outputs."""
    check_meeting_id(meeting_id)
    run = meeting_hub.get_run(meeting_id)
    if run is None or run.mode != "live":
        raise HTTPException(status_code=404, detail="No live session for this meeting.")
    await run.end_audio()
    return {"status": "ending", "meeting_id": meeting_id}


@router.post("/api/meetings/{meeting_id}/live/inject-demo")
async def live_inject_demo(meeting_id: str) -> dict:
    """Feed the bundled demo speech through the live pipeline (no mic needed)."""
    check_meeting_id(meeting_id)
    if not _DEMO_WAV.is_file():
        raise HTTPException(status_code=404, detail=f"Demo WAV missing at {_DEMO_WAV}.")
    run = meeting_hub.get_run(meeting_id)
    if run is None or run.mode != "live" or run.finished:
        raise HTTPException(status_code=409, detail="Start a live meeting first.")
    frames = pcm16_to_frames(wav_file_to_pcm16_mono_16k(_DEMO_WAV))
    for chunk in frames:
        await run.push_pcm("consultant", chunk)
    await run.end_audio()
    return {"status": "injected", "meeting_id": meeting_id, "frames": len(frames)}


@router.get("/api/live/health")
async def live_pipeline_health() -> dict:
    """Check that the Whisper model loads and the demo audio is present."""
    from app.transcription import preload_model

    try:
        await asyncio.to_thread(preload_model)
        whisper_ok, whisper_error = True, None
    except Exception as exc:  # noqa: BLE001 - missing package, model download failure, etc.
        whisper_ok, whisper_error = False, str(exc)
    return {"whisper_ok": whisper_ok, "whisper_error": whisper_error, "demo_wav_exists": _DEMO_WAV.is_file()}
