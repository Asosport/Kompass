from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import embeddings, llm, meeting_hub, vectorstore  # noqa: E402
from app.config import get_settings  # noqa: E402


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Tests never hit the Anthropic API, a real Qdrant or the dev database."""
    settings = get_settings()
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "kompass.db"))
    monkeypatch.setattr(settings, "api_token", None)
    monkeypatch.setattr(settings, "preload_models", False)
    embeddings.use_backend_for_tests("hash")
    vectorstore.reset_vector_store_for_tests(vectorstore.InMemoryVectorStore())
    meeting_hub._runs.clear()
