from __future__ import annotations

import os
from functools import lru_cache

import anthropic

MODEL_SONNET = "claude-sonnet-4-6"
MODEL_HAIKU = "claude-haiku-4-5-20251001"


@lru_cache(maxsize=1)
def _client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


async def call_sonnet(system: str, user: str, *, max_tokens: int = 2048) -> str:
    response = await _client().messages.create(
        model=MODEL_SONNET,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
    )
    return response.content[0].text


async def call_haiku(system: str, user: str, *, max_tokens: int = 1024) -> str:
    response = await _client().messages.create(
        model=MODEL_HAIKU,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
    )
    return response.content[0].text
