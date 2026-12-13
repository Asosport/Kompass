"""LLM failures become readable messages and reach the user as a warning."""

from __future__ import annotations

import asyncio
import json
from typing import ClassVar

import httpx2 as httpx
import pytest
from anthropic import AsyncAnthropic
from pydantic import BaseModel

from app import llm, selftest
from app.config import get_settings
from app.orchestrator import stream_run


class _Out(BaseModel):
    ok: bool


def _ok_message(payload: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    )


def _error(status: int, kind: str) -> httpx.Response:
    return httpx.Response(status, json={"type": "error", "error": {"type": kind, "message": "nope"}})


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch):
    """Point the LLM layer at a fake API; the test sets ``api.handler``."""

    class Fake:
        requests: ClassVar[list[dict]] = []
        handler = staticmethod(lambda body: _ok_message({"ok": True}))

    def transport(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        body["_beta"] = req.headers.get("anthropic-beta")
        Fake.requests.append(body)
        return Fake.handler(body)

    client = AsyncAnthropic(
        api_key="test", max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(transport))
    )
    monkeypatch.setattr(llm, "_client", client)
    monkeypatch.setattr(llm, "_fallbacks_rejected", False)
    monkeypatch.setattr(llm, "LLM_AVAILABLE", True)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "test")
    Fake.requests = []
    return Fake


@pytest.mark.parametrize(
    ("status", "kind", "expected_kind", "phrase"),
    [
        (401, "authentication_error", "auth", "rejected the API key"),
        (403, "permission_error", "permission", "may not use"),
        (404, "not_found_error", "model", "not found"),
        (402, "billing_error", "billing", "Billing"),
        (429, "rate_limit_error", "rate_limit", "Rate limited"),
        (529, "overloaded_error", "unavailable", "overloaded"),
    ],
)
def test_errors_are_readable(api, status: int, kind: str, expected_kind: str, phrase: str) -> None:
    api.handler = staticmethod(lambda body: _error(status, kind))
    with pytest.raises(llm.LLMError) as exc:
        asyncio.run(llm.cheap(system="s", user="u", schema=_Out))
    assert exc.value.kind == expected_kind
    assert phrase in str(exc.value)


def test_fallback_beta_rejection_retries_without_it_once(api) -> None:
    def handler(body: dict) -> httpx.Response:
        if body.get("fallbacks"):
            return _error(400, "invalid_request_error")
        return _ok_message({"ok": True})

    api.handler = staticmethod(handler)
    assert asyncio.run(llm.reason(system="s", user="u", schema=_Out)).ok
    assert [bool(r.get("fallbacks")) for r in api.requests] == [True, False]
    asyncio.run(llm.reason(system="s", user="u", schema=_Out))
    assert api.requests[-1].get("fallbacks") is None  # remembered: no more wasted calls


def test_other_bad_requests_are_not_masked(api) -> None:
    api.handler = staticmethod(lambda body: _error(400, "invalid_request_error"))
    with pytest.raises(llm.LLMError) as exc:
        asyncio.run(llm.reason(system="s", user="u", schema=_Out))
    assert exc.value.kind == "bad_request"
    assert llm._fallbacks_rejected is False


def test_run_warns_when_claude_calls_fail(api) -> None:
    api.handler = staticmethod(lambda body: _error(401, "authentication_error"))

    async def collect() -> list:
        return [e async for e in stream_run("m-warn", "The client wants a dashboard by June. " * 20)]

    events = asyncio.run(collect())
    warnings = [e for e in events if e.event == "warning"]
    assert len(warnings) == 1
    assert "rejected the API key" in warnings[0].message
    assert events[-1].event == "done"  # placeholders still produce a full run


def test_run_without_key_says_so_up_front() -> None:
    async def collect() -> list:
        return [e async for e in stream_run("m-nokey", "Dashboard by June. " * 20)]

    events = asyncio.run(collect())
    assert events[1].event == "warning" and "ANTHROPIC_API_KEY" in events[1].message


def test_selftest_reports_each_tier(api, capsys: pytest.CaptureFixture[str]) -> None:
    def handler(body: dict) -> httpx.Response:
        if body["model"] == get_settings().cheap_model:
            return _error(404, "not_found_error")
        return _ok_message({"ok": True})

    api.handler = staticmethod(handler)
    assert asyncio.run(selftest.run()) == 1
    out = capsys.readouterr().out
    assert "OK" in out and "reasoning" in out
    assert "FAIL" in out and "not found" in out
