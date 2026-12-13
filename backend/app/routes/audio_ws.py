from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.audio_frame import AudioFrameError, parse_frame
from app.meeting_hub import get_hub
from app.routes.ids import MEETING_ID_RE

logger = logging.getLogger(__name__)

router = APIRouter()


@router.websocket("/ws/audio/{meeting_id}")
async def audio_stream(websocket: WebSocket, meeting_id: str) -> None:
    """Framed 16 kHz mono PCM from the browser (see frontend/src/lib/wsClient.ts)."""
    if not MEETING_ID_RE.fullmatch(meeting_id):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    hub = get_hub(meeting_id)
    logger.info("Audio WebSocket connected for meeting %s", meeting_id)
    try:
        while True:
            frame = await websocket.receive_bytes()
            try:
                source, pcm = parse_frame(frame)
            except AudioFrameError as exc:
                logger.warning("Bad audio frame for %s: %s", meeting_id, exc)
                continue
            await hub.push_pcm(source, pcm)
    except WebSocketDisconnect:
        logger.info("Audio WebSocket closed for meeting %s", meeting_id)
        await hub.end_audio()
