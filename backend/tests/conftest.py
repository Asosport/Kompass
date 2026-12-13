from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import llm, vectorstore  # noqa: E402


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never hit the Anthropic API or a real Qdrant unless they opt in."""
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)
    vectorstore.reset_vector_store_for_tests(vectorstore.InMemoryVectorStore())
