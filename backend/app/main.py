from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes import audio_ws, documents, meetings

app = FastAPI(title="Kompass API", version="0.2.0")


@app.on_event("startup")
async def _preload_whisper() -> None:
    """Load Whisper in the background so the first live mic chunk is faster."""
    from app.transcription import preload_model  # noqa: PLC0415

    asyncio.create_task(asyncio.to_thread(preload_model))

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(meetings.router)
app.include_router(documents.router)
app.include_router(audio_ws.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
