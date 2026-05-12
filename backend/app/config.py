from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from the environment.

    All keys are optional so the scaffold remains runnable in CI and on
    developer machines without secrets. Agents that need a key check for
    its presence and fall back to stub behaviour when it is missing.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anthropic_api_key: str | None = None
    openai_api_key: str | None = None

    qdrant_host: str = "localhost"
    qdrant_port: int = 6333

    reasoning_model: str = "claude-sonnet-4-5"
    cheap_model: str = "claude-haiku-4-5"


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return a cached Settings instance.

    Cached so that tests can monkeypatch environment variables via a fresh
    Settings() call without paying repeated env parsing costs in prod.
    """
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
