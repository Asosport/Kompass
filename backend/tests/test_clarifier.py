from __future__ import annotations

import asyncio

import pytest

from app import llm
from app.agents import clarifier
from app.models import ClarificationBatch, ClarificationItem

LONG = "The client wants a revenue dashboard live before the board meeting. " * 6


def _ctx(text: str = LONG, asked: list[str] | None = None) -> dict:
    return {
        "recent_text": text,
        "word_count": len(text.split()),
        "document_context": None,
        "asked_questions": asked or [],
    }


def test_thin_transcript_returns_nothing() -> None:
    assert asyncio.run(clarifier.run(_ctx("Hello everyone, can you hear me?"))) == []


def test_fallback_without_key() -> None:
    items = asyncio.run(clarifier.run(_ctx()))
    assert {i.priority for i in items} == {"high", "medium", "low"}


def test_llm_prompt_carries_window_and_asked_questions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)
    seen: dict = {}

    async def fake_reason(**kwargs: object) -> ClarificationBatch:
        seen.update(kwargs)
        return ClarificationBatch(
            items=[
                ClarificationItem(
                    priority="high",
                    question="Which KPI defines success for the dashboard?",
                    rationale="Without a target metric we cannot scope the data model.",
                )
            ]
        )

    monkeypatch.setattr(llm, "reason", fake_reason)
    items = asyncio.run(clarifier.run(_ctx(asked=["Who signs off the plan?"])))

    assert [i.question for i in items] == ["Which KPI defines success for the dashboard?"]
    assert seen["schema"] is ClarificationBatch
    assert "Who signs off the plan?" in str(seen["user"])
    assert "revenue dashboard" in str(seen["user"])


def test_llm_failure_yields_no_questions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)

    async def boom(**_: object) -> ClarificationBatch:
        raise llm.LLMError("refused")

    monkeypatch.setattr(llm, "reason", boom)
    assert asyncio.run(clarifier.run(_ctx())) == []
