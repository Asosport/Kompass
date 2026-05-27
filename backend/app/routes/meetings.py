from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from pathlib import Path

from app.audio_util import pcm16_to_frames, wav_file_to_pcm16_mono_16k
from app.meeting_hub import get_hub
from app.models import AgentEvent
from app.orchestrator import stream_run
from app.sse import encode_done, encode_sse

_DEMO_WAV = (
    Path(__file__).resolve().parent.parent.parent / "data" / "sample_audio" / "demo_speech.wav"
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/meetings", tags=["meetings"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class StreamRequest(BaseModel):
    transcript: str | None = None
    live: bool = False


async def _event_stream_from_orchestrator(
    meeting_id: str,
    transcript: str | None,
    live: bool,
    document_context: str | None = None,
) -> AsyncIterator[str]:
    if live:
        hub = get_hub(meeting_id)
        if document_context:
            hub.set_document_context(document_context)
        queue = hub.attach_subscriber()
        try:
            await hub.start_orchestrator()
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    break
                yield encode_sse(event)
        finally:
            hub.detach_subscriber(queue)
        yield encode_done(meeting_id)
        return

    source = transcript or "Kickoff meeting transcript placeholder."
    try:
        async for event in stream_run(
            meeting_id=meeting_id,
            transcript_source=source,
            document_context=document_context,
        ):
            yield encode_sse(event)
    except Exception:
        logger.exception("Orchestrator failed for meeting %s", meeting_id)
        err = AgentEvent(
            event="update",
            source="orchestrator",
            message="Run failed — check backend logs. Partial results may be missing.",
        )
        yield encode_sse(err)
    yield encode_done(meeting_id)


def _stream_response(meeting_id: str, transcript: str | None, live: bool) -> StreamingResponse:
    hub = get_hub(meeting_id) if live else None
    doc_ctx = hub.document_context if hub else None

    async def generate() -> AsyncIterator[str]:
        async for chunk in _event_stream_from_orchestrator(
            meeting_id, transcript, live, document_context=doc_ctx
        ):
            yield chunk

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get("/{meeting_id}/stream")
async def meeting_stream(
    meeting_id: str,
    transcript: str | None = Query(default=None),
    live: bool = Query(default=False),
) -> StreamingResponse:
    return _stream_response(meeting_id, transcript, live)


@router.post("/{meeting_id}/stream")
async def meeting_stream_post(meeting_id: str, body: StreamRequest) -> StreamingResponse:
    """Start SSE with transcript in JSON body (avoids URL length limits)."""
    return _stream_response(meeting_id, body.transcript, body.live)


@router.post("/{meeting_id}/audio/pcm")
async def ingest_pcm_chunk(
    meeting_id: str,
    request: Request,
    source: str = Query(default="consultant"),
) -> dict:
    """Ingest raw int16 16 kHz mono PCM (same queue as WebSocket audio)."""
    body = await request.body()
    if len(body) < 2:
        return {"ok": False, "error": "empty body"}
    label = source if source in ("consultant", "client") else "consultant"
    hub = get_hub(meeting_id)
    await hub.start_orchestrator()
    await hub.push_pcm(label, bytes(body))
    return {"ok": True, "bytes": len(body), "source": label}


@router.post("/{meeting_id}/live/inject-demo")
async def live_inject_demo(meeting_id: str) -> dict:
    """Push bundled demo speech through the live PCM → Whisper pipeline (no mic).

    Start a live meeting (SSE) first, then call this to verify transcription works.
    """
    if not _DEMO_WAV.is_file():
        return {
            "status": "error",
            "message": f"Demo WAV missing at {_DEMO_WAV}. Run scripts/make_demo_wav.ps1.",
        }
    hub = get_hub(meeting_id)
    pcm = wav_file_to_pcm16_mono_16k(_DEMO_WAV)
    frames = pcm16_to_frames(pcm)
    for chunk in frames:
        await hub.push_pcm("consultant", chunk)
    await hub.end_pcm_stream()
    return {
        "status": "injected",
        "meeting_id": meeting_id,
        "frames": len(frames),
        "pcm_bytes": len(pcm),
    }


@router.get("/{meeting_id}/live/health")
async def live_pipeline_health(meeting_id: str) -> dict:
    """Quick check that Whisper and demo audio are available."""
    from app.transcription import preload_model  # noqa: PLC0415

    whisper_ok = True
    whisper_error: str | None = None
    try:
        preload_model()
    except Exception as exc:
        whisper_ok = False
        whisper_error = str(exc)
    return {
        "meeting_id": meeting_id,
        "whisper_ok": whisper_ok,
        "whisper_error": whisper_error,
        "demo_wav_exists": _DEMO_WAV.is_file(),
        "demo_wav_path": str(_DEMO_WAV),
    }


@router.post("/{meeting_id}/live/stop")
async def live_stop(meeting_id: str) -> dict:
    """End live audio ingestion and run synthesis when the user stops the meeting."""
    hub = get_hub(meeting_id)
    await hub.end_live_session()
    return {"status": "ending", "meeting_id": meeting_id}


@router.get("/{meeting_id}/clarifications/stream")
async def clarifications_stream(
    meeting_id: str,
    transcript: str = Query(default="Kickoff meeting transcript placeholder."),
) -> StreamingResponse:
    return _stream_response(meeting_id, transcript, live=False)
