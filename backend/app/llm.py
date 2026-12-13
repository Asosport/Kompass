"""Single LLM entry point for every Kompass agent.

All agents get validated Pydantic objects back through the SDK's structured
outputs (``messages.parse`` with ``output_format``). There is no free-text
JSON parsing anywhere: if the model output does not validate, the call
raises and the calling agent falls back to its deterministic stub.
"""

from __future__ import annotations

import logging
from typing import Literal, TypeVar

from anthropic import AsyncAnthropic
from pydantic import BaseModel

from app.config import get_settings

logger = logging.getLogger(__name__)

BaseModelT = TypeVar("BaseModelT", bound=BaseModel)
Effort = Literal["low", "medium", "high"]

LLM_AVAILABLE: bool = get_settings().anthropic_api_key is not None
"""True when ANTHROPIC_API_KEY is set. Agents branch on this to use their
deterministic stubs in CI and unkeyed dev environments."""

_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_client: AsyncAnthropic | None = None


class LLMError(RuntimeError):
    """The model call failed, was refused, or did not match the schema."""


def _get_client() -> AsyncAnthropic:
    global _client
    key = get_settings().anthropic_api_key
    if not key:
        raise LLMError("LLM call attempted without ANTHROPIC_API_KEY. Check llm.LLM_AVAILABLE.")
    if _client is None:
        _client = AsyncAnthropic(api_key=key)
    return _client


async def _structured(
    *,
    model: str,
    system: str,
    user: str,
    schema: type[BaseModelT],
    max_tokens: int,
    effort: Effort,
    refusal_fallback: bool,
) -> BaseModelT:
    client = _get_client()
    kwargs: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "output_format": schema,
        "output_config": {"effort": effort},
    }
    if refusal_fallback:
        kwargs["betas"] = [_FALLBACK_BETA]
        kwargs["fallbacks"] = "default"

    response = await client.beta.messages.parse(**kwargs)

    if response.stop_reason == "refusal":
        raise LLMError(f"Model refused the request ({schema.__name__}).")
    if response.stop_reason == "max_tokens":
        raise LLMError(f"Output truncated at max_tokens={max_tokens} ({schema.__name__}).")
    parsed = response.parsed_output
    if parsed is None:
        raise LLMError(f"No parsed output for {schema.__name__}.")
    return parsed


async def reason(
    *,
    system: str,
    user: str,
    schema: type[BaseModelT],
    max_tokens: int = 8000,
    effort: Effort = "high",
) -> BaseModelT:
    """Reasoning-tier call (clarifier, synthesis, drafts, plan)."""
    settings = get_settings()
    return await _structured(
        model=settings.reasoning_model,
        system=system,
        user=user,
        schema=schema,
        max_tokens=max_tokens,
        effort=effort,
        refusal_fallback=settings.llm_refusal_fallbacks,
    )


async def cheap(
    *,
    system: str,
    user: str,
    schema: type[BaseModelT],
    max_tokens: int = 4000,
    effort: Effort = "low",
) -> BaseModelT:
    """Cheap-tier call for simple extraction/classification work."""
    return await _structured(
        model=get_settings().cheap_model,
        system=system,
        user=user,
        schema=schema,
        max_tokens=max_tokens,
        effort=effort,
        refusal_fallback=False,  # no server-side fallback for the Haiku tier
    )
