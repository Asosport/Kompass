from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import __version__, embeddings, llm, meeting_hub, store
from app.auth import TokenAuthMiddleware
from app.config import get_settings
from app.routes import audio_ws, documents, meetings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    await asyncio.to_thread(store.init_db)
    if not llm.LLM_AVAILABLE:
        logger.warning("ANTHROPIC_API_KEY is not set: every agent returns stub output.")
    if not settings.api_token:
        logger.warning("API_TOKEN is not set: the API is open to anyone who can reach it.")

    async def preload() -> None:
        from app.transcription import preload_model

        try:
            await asyncio.to_thread(preload_model)
        except Exception:
            logger.exception("Whisper preload failed; live transcription will not work.")
        await asyncio.to_thread(embeddings.active_backend)

    task = asyncio.create_task(preload()) if settings.preload_models else None
    yield
    if task is not None:
        task.cancel()
    await meeting_hub.shutdown()


app = FastAPI(title="Kompass API", version=__version__, lifespan=lifespan)

# Order matters: CORS must wrap auth so 401s still carry CORS headers.
app.add_middleware(TokenAuthMiddleware)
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
    return {
        "status": "ok",
        "version": __version__,
        "llm": llm.LLM_AVAILABLE,
        "auth_required": bool(get_settings().api_token),
        "embeddings": embeddings.backend_name(),
    }


# --- built frontend ---------------------------------------------------------
# Registered last so every API route wins. Unknown paths get index.html so
# client-side routes (/history, /plan) survive a reload.

_static = get_settings().static_dir
if _static and (Path(_static) / "index.html").is_file():
    _static_root = Path(_static).resolve()
    _RESERVED = ("api/", "ws/", "health")

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str) -> FileResponse:
        if path.startswith(_RESERVED):
            raise HTTPException(status_code=404)
        candidate = (_static_root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(_static_root):
            # Vite fingerprints everything under assets/, so it can be cached forever.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(candidate, headers={"Cache-Control": cache})
        return FileResponse(_static_root / "index.html", headers={"Cache-Control": "no-cache"})
