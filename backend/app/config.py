from __future__ import annotations

from functools import lru_cache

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

    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    # Bumped when the embedding function changes: old vectors are incompatible.
    qdrant_collection: str = "kompass_docs_v2"

    # Local transcription. "base" is fast on CPU; "small" is noticeably more
    # accurate if the machine can keep up.
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"

    # Comma-separated list of allowed browser origins (regex alternatives
    # are built from it). Defaults cover the Vite dev server.
    cors_origin_regex: str = r"http://(localhost|127\.0\.0\.1)(:\d+)?"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
