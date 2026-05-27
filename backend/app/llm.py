from __future__ import annotations

from typing import TypeVar

from anthropic import AsyncAnthropic
from pydantic import BaseModel

from app.config import get_settings

BaseModelT = TypeVar("BaseModelT", bound=BaseModel)


def _client_or_none() -> AsyncAnthropic | None:
    key = get_settings().anthropic_api_key
    if not key:
        return None
    return AsyncAnthropic(api_key=key)


LLM_AVAILABLE: bool = get_settings().anthropic_api_key is not None
"""True when ANTHROPIC_API_KEY is set. Callers branch on this to fall back
to deterministic stubs in CI and unkeyed dev environments."""


_STRUCTURED_TOOL_NAME = "emit_structured_output"


async def _structured_call(
    *,
    model: str,
    system: str,
    user: str,
    schema: type[BaseModelT],
    max_tokens: int = 1024,
) -> BaseModelT:
    """Force Claude to emit a single tool call whose input matches ``schema``.

    This is the idiomatic way to get validated structured output from
    Anthropic: register one tool, pin ``tool_choice`` to it, and parse the
    tool input through Pydantic on the way back.
    """
    client = _client_or_none()
    if client is None:
        raise RuntimeError(
            "LLM call attempted without ANTHROPIC_API_KEY set. "
            "Check llm.LLM_AVAILABLE before calling."
        )

    json_schema = schema.model_json_schema()
    response = await client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        tools=[
            {
                "name": _STRUCTURED_TOOL_NAME,
                "description": (
                    f"Emit the {schema.__name__} payload required by the caller. "
                    "Populate every field; do not return free text."
                ),
                "input_schema": json_schema,
            }
        ],
        tool_choice={"type": "tool", "name": _STRUCTURED_TOOL_NAME},
    )

    for block in response.content:
        if getattr(block, "type", None) == "tool_use" and block.name == _STRUCTURED_TOOL_NAME:
            raw = block.input
            if isinstance(raw, dict):
                return schema.model_validate(raw)
            return schema.model_validate_json(str(raw))

    raise RuntimeError(
        f"Anthropic response did not include a '{_STRUCTURED_TOOL_NAME}' tool_use block."
    )


async def reason(
    *,
    system: str,
    user: str,
    schema: type[BaseModelT],
    max_tokens: int = 2048,
) -> BaseModelT:
    """Run a reasoning-grade call (Claude Sonnet 4.5) with structured output."""
    return await _structured_call(
        model=get_settings().reasoning_model,
        system=system,
        user=user,
        schema=schema,
        max_tokens=max_tokens,
    )


async def cheap(
    *,
    system: str,
    user: str,
    schema: type[BaseModelT],
    max_tokens: int = 1024,
) -> BaseModelT:
    """Run a cheap-tier call (Claude Haiku) with structured output.

    Decision trigger lives in docs/TECH_STACK.md section 3: if cheap-task
    spend dominates the first cost report, swap the model id here for
    GPT-4o-mini and route through a new OpenAI client.
    """
    return await _structured_call(
        model=get_settings().cheap_model,
        system=system,
        user=user,
        schema=schema,
        max_tokens=max_tokens,
    )


# ---------------------------------------------------------------------------
# Plain-text helpers used by Lawer's agents (communicator / status / synthesizer).
# Kept alongside the structured `reason`/`cheap` API so both lanes share one client.
# ---------------------------------------------------------------------------

MODEL_SONNET = "claude-sonnet-4-6"
MODEL_HAIKU = "claude-haiku-4-5-20251001"


async def _plain_call(*, model: str, system: str, user: str, max_tokens: int) -> str:
    client = _client_or_none()
    if client is None:
        raise RuntimeError(
            "LLM call attempted without ANTHROPIC_API_KEY set. "
            "Check llm.LLM_AVAILABLE before calling."
        )
    response = await client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
    )
    return response.content[0].text


async def call_sonnet(system: str, user: str, *, max_tokens: int = 2048) -> str:
    """Plain-text Sonnet call. Use `reason()` instead when you need structured output."""
    return await _plain_call(model=MODEL_SONNET, system=system, user=user, max_tokens=max_tokens)


async def call_haiku(system: str, user: str, *, max_tokens: int = 1024) -> str:
    """Plain-text Haiku call. Use `cheap()` instead when you need structured output."""
    return await _plain_call(model=MODEL_HAIKU, system=system, user=user, max_tokens=max_tokens)
