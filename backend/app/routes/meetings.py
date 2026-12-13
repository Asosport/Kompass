from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import meeting_hub
from app.audio_util import pcm16_to_frames, wav_file_to_pcm16_mono_16k
from app.models import TeamMember
from app.orchestrator import stream_run
from app.routes.ids import check_meeting_id
from app.sse import KEEPALIVE, encode_sse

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


async def _paste_events(meeting_id: str, body: StreamRequest) -> AsyncIterator[str]:
    async for event in stream_run(
        meeting_id=meeting_id,
        transcript_source=body.transcript,
        document_context=meeting_hub.get_document(meeting_id),
        team=body.team,
    ):
        yield encode_sse(event)


async def _live_events(meeting_id: str, body: StreamRequest) -> AsyncIterator[str]:
    hub = meeting_hub.get_hub(meeting_id)
    if hub.document_context is None:
        hub.document_context = meeting_hub.get_document(meeting_id)
    if body.team and not hub.team:
        hub.team = body.team
    queue = hub.attach_subscriber()
    hub.start()
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15.0)
            except TimeoutError:
                yield KEEPALIVE
                continue
            if event is None:
                break
            yield encode_sse(event)
    finally:
        hub.detach_subscriber(queue)


@router.post("/api/meetings/{meeting_id}/stream")
async def meeting_stream(meeting_id: str, body: StreamRequest) -> StreamingResponse:
    """Run a meeting and stream agent events as SSE.

    ``live=false``: process the pasted transcript.
    ``live=true``: attach to the live session fed by ``/ws/audio/{meeting_id}``.
    """
    check_meeting_id(meeting_id)
    events = _live_events(meeting_id, body) if body.live else _paste_events(meeting_id, body)
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/api/meetings/{meeting_id}/live/stop")
async def live_stop(meeting_id: str) -> dict:
    """End audio ingestion; the live run then drafts its outputs."""
    check_meeting_id(meeting_id)
    hub = meeting_hub.existing_hub(meeting_id)
    if hub is None:
        raise HTTPException(status_code=404, detail="No live session for this meeting.")
    await hub.end_audio()
    return {"status": "ending", "meeting_id": meeting_id}


@router.post("/api/meetings/{meeting_id}/live/inject-demo")
async def live_inject_demo(meeting_id: str) -> dict:
    """Feed the bundled demo speech through the live pipeline (no mic needed).

    Start a live meeting first, then call this to verify transcription works.
    """
    check_meeting_id(meeting_id)
    if not _DEMO_WAV.is_file():
        raise HTTPException(status_code=404, detail=f"Demo WAV missing at {_DEMO_WAV}.")
    hub = meeting_hub.existing_hub(meeting_id)
    if hub is None:
        raise HTTPException(status_code=409, detail="Start a live meeting first.")
    pcm = wav_file_to_pcm16_mono_16k(_DEMO_WAV)
    frames = pcm16_to_frames(pcm)
    for chunk in frames:
        await hub.push_pcm("consultant", chunk)
    await hub.end_audio()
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
    return {
        "whisper_ok": whisper_ok,
        "whisper_error": whisper_error,
        "demo_wav_exists": _DEMO_WAV.is_file(),
    }
