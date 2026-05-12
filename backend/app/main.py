from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.orchestrator import stream_run
from app.transcription import transcribe

app = FastAPI(title="Kompass API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _encode_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/api/meetings/{meeting_id}/clarifications/stream")
async def clarifications_stream(
    meeting_id: str,
    transcript: str = Query(default="Kickoff meeting transcript placeholder."),
) -> StreamingResponse:
    async def event_stream() -> AsyncIterator[str]:
        async for event in stream_run(meeting_id=meeting_id, transcript_source=transcript):
            payload = {
                "source": event.source,
                "message": event.message,
                "timestamp": event.timestamp.isoformat(),
            }
            yield _encode_sse(event.event, payload)
        yield _encode_sse("done", {"message": "Stream finished."})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.websocket("/ws/audio/{meeting_id}")
async def audio_stream(
    websocket: WebSocket,
    meeting_id: str,
    source: str = Query(default="consultant"),
) -> None:
    """Accepts raw 16 kHz mono PCM chunks from the frontend.

    Query param ?source=consultant|client lets the frontend label each stream.
    Open two connections (one per source) from the AudioWorklet.
    """
    await websocket.accept()
    try:
        while True:
            chunk: bytes = await websocket.receive_bytes()
            segments = await transcribe(chunk, source=source)
            for seg in segments:
                await websocket.send_json(
                    {
                        "meeting_id": meeting_id,
                        "speaker": seg.speaker,
                        "text": seg.text,
                        "start": seg.start_seconds,
                        "end": seg.end_seconds,
                    }
                )
    except WebSocketDisconnect:
        pass

