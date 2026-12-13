from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from the environment / ``backend/.env``.

    Every key is optional so the app stays runnable in CI and on machines
    without secrets. Agents check ``llm.LLM_AVAILABLE`` and fall back to
    deterministic stubs when no Anthropic key is configured.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anthropic_api_key: str | None = None

    # Reasoning tier (clarifier, synthesis, drafts, plan) and cheap tier.
    reasoning_model: str = "claude-sonnet-5-5"
    cheap_model: str = "claude-haiku-5-5"
    # Server-side refusal fallback for the reasoning tier (beta). Turn off if
    # your account or platform does not support it.
    llm_refusal_fallbacks: bool = True

    # SQLite file for meetings, event history and uploaded documents.
    database_path: str = str(Path(__file__).resolve().parents[1] / "data" / "kompass.db")

    # Built frontend (frontend/dist) to serve from this process, so the whole
    # app runs on one port. Unset in development, where Vite serves the UI.
    static_dir: str | None = None

    # Shared access token. When set, every /api route and the audio socket
    # require it. Leave unset only for local development.
    api_token: str | None = None

    @field_validator("anthropic_api_key", "api_token", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # `.env.example` ships `ANTHROPIC_API_KEY=` and `API_TOKEN=`: an empty
        # value means "not set", and stray spaces from a paste are not part of a key.
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    # "auto" uses fastembed (semantic, local ONNX model) when it is installed
    # and loads, otherwise the dependency-free hashing embedder. Force with
    # "fastembed" or "hash".
    embedding_backend: str = "auto"
    fastembed_model: str = "BAAI/bge-small-en-v1.5"

    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    # Bumped when the embedding function changes: old vectors are incompatible.
    qdrant_collection: str = "kompass_docs_v2"

    # Local transcription. "base" is fast on CPU; "small" is noticeably more
    # accurate if the machine can keep up.
    # Load Whisper and the embedding model at startup instead of on first use.
    preload_models: bool = True
    # "base" runs ~0.2x realtime per channel on 4 CPU cores; "small" is more
    # accurate but ~0.5x per channel, too tight for two live channels unless
    # the machine has 8+ cores or a GPU.
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    # Vocabulary hint for Whisper: product, client and project names it would
    # otherwise mishear. Comma-separated words are fine.
    whisper_vocabulary: str = "Kompass, KPI, dashboard, stakeholder, milestone, sprint, scope"

    # Regex of allowed browser origins. The default covers the Vite dev server.
    cors_origin_regex: str = r"http://(localhost|127\.0\.0\.1)(:\d+)?"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
