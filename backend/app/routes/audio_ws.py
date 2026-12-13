from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.audio_frame import AudioFrameError, parse_frame
from app.auth import websocket_token_ok
from app.meeting_hub import wait_for_run
from app.routes.ids import MEETING_ID_RE

logger = logging.getLogger(__name__)

router = APIRouter()

# Application close codes (4000-4999 are free for apps).
CLOSE_UNAUTHORIZED = 4401
CLOSE_NO_LIVE_RUN = 4404


@router.websocket("/ws/audio/{meeting_id}")
async def audio_stream(websocket: WebSocket, meeting_id: str) -> None:
    """Framed 16 kHz mono PCM from the browser (see frontend/src/lib/wsClient.ts)."""
    if not MEETING_ID_RE.fullmatch(meeting_id):
        await websocket.close(code=1008)
        return
    if not websocket_token_ok(websocket):
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    run = await wait_for_run(meeting_id)
    if run is None or run.mode != "live" or run.finished:
        await websocket.close(code=CLOSE_NO_LIVE_RUN)
        return

    await websocket.accept()
    logger.info("Audio socket open for meeting %s", meeting_id)
    try:
        while True:
            frame = await websocket.receive_bytes()
            try:
                source, pcm = parse_frame(frame)
            except AudioFrameError as exc:
                logger.warning("Bad audio frame for %s: %s", meeting_id, exc)
                continue
            await run.push_pcm(source, pcm)
    except WebSocketDisconnect:
        logger.info("Audio socket closed for meeting %s", meeting_id)
        await run.end_audio()
