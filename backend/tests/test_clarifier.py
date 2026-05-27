from __future__ import annotations

import asyncio
import warnings

import pytest

from app import llm
from app.agents import clarifier
from app.models import ClarificationBatch, ClarificationItem


@pytest.fixture(autouse=True)
def _reset_fallback_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset the once-per-process warning flag so each test starts clean."""
    monkeypatch.setattr(clarifier, "_FALLBACK_WARNING_EMITTED", False)


def _rich_context(preview: str) -> dict:
    return {
        "transcript_preview": preview,
        "full_text": f"{preview} " + "Additional meeting context. " * 8,
        "word_count": 40,
    }


def test_clarifier_fallback_when_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", False)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        items = asyncio.run(clarifier.run(_rich_context("Client wants a dashboard.")))

    assert len(items) == 3
    assert all(isinstance(item, ClarificationItem) for item in items)
    assert {item.priority for item in items} == {"high", "medium", "low"}

    fallback_warnings = [w for w in caught if issubclass(w.category, RuntimeWarning)]
    assert fallback_warnings, "Expected a RuntimeWarning when ANTHROPIC_API_KEY is missing."


def test_clarifier_uses_llm_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)

    fixture = ClarificationBatch(
        items=[
            ClarificationItem(
                priority="high",
                question="Which business KPI defines success for the dashboard?",
                rationale="Without a target metric we cannot scope the data model.",
            ),
            ClarificationItem(
                priority="medium",
                question="Who owns sign-off on the weekly status email?",
                rationale="Locks the approval path before drafts start flowing.",
            ),
        ]
    )

    calls: list[dict] = []

    async def fake_reason(*, system: str, user: str, schema: type) -> ClarificationBatch:
        calls.append({"system": system, "user": user, "schema": schema})
        return fixture

    monkeypatch.setattr(llm, "reason", fake_reason)

    items = asyncio.run(
        clarifier.run(_rich_context("Client mentioned a dashboard and a Friday review."))
    )

    assert items == fixture.items
    assert len(calls) == 1
    assert calls[0]["schema"] is ClarificationBatch
    assert "dashboard" in calls[0]["user"].lower()


def test_clarifier_falls_back_when_llm_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)

    async def boom(*, system: str, user: str, schema: type) -> ClarificationBatch:
        raise RuntimeError("simulated upstream failure")

    monkeypatch.setattr(llm, "reason", boom)

    items = asyncio.run(clarifier.run(_rich_context("anything")))

    assert len(items) == 3
    assert all(isinstance(item, ClarificationItem) for item in items)


def test_clarifier_thin_transcript_guard() -> None:
    items = asyncio.run(clarifier.run({"transcript_preview": "Hi", "word_count": 2}))
    assert len(items) == 1
    assert items[0].priority == "low"


def test_clarification_item_rejects_invalid_priority() -> None:
    with pytest.raises(ValueError):
        ClarificationItem(
            priority="urgent",  # type: ignore[arg-type]
            question="Is the priority enum still {high, medium, low}?",
            rationale="Pins the contract the LLM tool schema relies on.",
        )


def test_clarification_batch_enforces_bounds() -> None:
    valid_item = ClarificationItem(
        priority="medium",
        question="Does the batch enforce its bounds?",
        rationale="Guard against an LLM emitting an empty or oversized list.",
    )

    with pytest.raises(ValueError):
        ClarificationBatch(items=[])

    with pytest.raises(ValueError):
        ClarificationBatch(items=[valid_item] * 9)
