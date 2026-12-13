from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import llm
from app.config import get_settings
from app.routes import audio_ws, documents, meetings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if not llm.LLM_AVAILABLE:
        logger.warning("ANTHROPIC_API_KEY is not set: every agent returns stub output.")

    async def preload() -> None:
        from app.transcription import preload_model

        try:
            await asyncio.to_thread(preload_model)
        except Exception:
            logger.exception("Whisper preload failed; live transcription will not work.")

    task = asyncio.create_task(preload())
    yield
    task.cancel()


app = FastAPI(title="Kompass API", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=get_settings().cors_origin_regex,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(meetings.router)
app.include_router(documents.router)
app.include_router(audio_ws.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "llm": llm.LLM_AVAILABLE}
