"""Single LLM entry point for every Kompass agent.

All agents get validated Pydantic objects back through the SDK's structured
outputs (``messages.parse`` with ``output_format``). There is no free-text
JSON parsing anywhere: if the model output does not validate, the call
raises and the calling agent falls back to its deterministic stub.

Failures are turned into one readable sentence (bad key, unknown model, no
credit, ...) and collected per run, so the orchestrator can tell the user
that part of the output is placeholder text instead of failing silently.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Literal, TypeVar

import anthropic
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
# Set when the account rejects the refusal-fallback beta; later calls skip it.
_fallbacks_rejected = False

_run_failures: ContextVar[list[str] | None] = ContextVar("llm_run_failures", default=None)


class LLMError(RuntimeError):
    """The model call failed, was refused, or did not match the schema."""

    def __init__(self, message: str, kind: str = "error") -> None:
        super().__init__(message)
        self.kind = kind


def track_failures() -> list[str]:
    """Collect LLM failure messages for the current task and tasks it starts."""
    failures: list[str] = []
    _run_failures.set(failures)
    return failures


def _record(message: str) -> None:
    failures = _run_failures.get()
    if failures is not None and message not in failures:
        failures.append(message)


def describe_error(exc: Exception, model: str) -> tuple[str, str]:
    """(kind, one readable sentence) for an SDK exception. Most specific first."""
    if isinstance(exc, anthropic.AuthenticationError):
        return "auth", "Anthropic rejected the API key (401). Check ANTHROPIC_API_KEY."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return "permission", f"This API key may not use {model} (403)."
    if isinstance(exc, anthropic.NotFoundError):
        return "model", (
            f"Model {model} was not found or is not available to this account (404). "
            "Set REASONING_MODEL / CHEAP_MODEL to a model your account can use."
        )
    if isinstance(exc, anthropic.RateLimitError):
        return "rate_limit", "Rate limited or the account's spend cap was reached (429)."
    if isinstance(exc, anthropic.BadRequestError):
        return "bad_request", f"Anthropic rejected the request (400): {exc.message}"
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code == 402:
            return "billing", "Billing problem on the Anthropic account (402). Add credit in the Console."
        if exc.status_code in (500, 503, 504, 529):
            return "unavailable", f"The Anthropic API is overloaded or unavailable ({exc.status_code})."
        return "api", f"Anthropic API error ({exc.status_code}): {exc.message}"
    if isinstance(exc, anthropic.APIConnectionError):
        return "network", "Could not reach the Anthropic API (network, DNS or proxy problem)."
    return "error", f"{type(exc).__name__}: {exc}"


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
    global _fallbacks_rejected
    use_fallbacks = refusal_fallback and not _fallbacks_rejected
    try:
        try:
            response = await client.beta.messages.parse(**_with_fallbacks(kwargs, use_fallbacks))
        except anthropic.BadRequestError:
            if not use_fallbacks:
                raise
            # Possibly an account without the refusal-fallback beta. Retry once
            # without it; only remember that if the plain request then works.
            response = await client.beta.messages.parse(**kwargs)
            _fallbacks_rejected = True
            logger.warning("Refusal fallbacks rejected for this account; continuing without them.")
    except anthropic.APIError as exc:
        kind, message = describe_error(exc, model)
        _record(message)
        raise LLMError(message, kind) from exc

    if response.stop_reason == "refusal":
        _record("Claude declined part of the request.")
        raise LLMError(f"Model refused the request ({schema.__name__}).", "refusal")
    if response.stop_reason == "max_tokens":
        _record("A Claude answer was cut off at the output limit.")
        raise LLMError(f"Output truncated at max_tokens={max_tokens} ({schema.__name__}).", "truncated")
    parsed = response.parsed_output
    if parsed is None:
        _record("Claude returned output that did not match the expected format.")
        raise LLMError(f"No parsed output for {schema.__name__}.", "format")
    return parsed


def _with_fallbacks(kwargs: dict, enabled: bool) -> dict:
    if not enabled:
        return kwargs
    return {**kwargs, "betas": [_FALLBACK_BETA], "fallbacks": "default"}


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
