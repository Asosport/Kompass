"""Question deduplication for the streaming Clarifier loop.

The orchestrator runs the Clarifier on a rolling window of transcript
text. Each pass tends to surface a few questions that overlap with what
the previous pass already pushed to the UI. We dedupe at the boundary so
the panel stays stable as the meeting progresses.

Two strategies, in priority order:

1. **Embedding cosine similarity** when ``OPENAI_API_KEY`` is set. Uses
   ``text-embedding-3-small`` (1536 dims, cheap) with a default threshold
   of 0.85. This catches paraphrases like "what is the success metric?"
   vs "how do we measure success?" that a string match misses.

2. **Token-set Jaccard similarity** fallback when no key is available.
   Threshold defaults to 0.7. Coarser but completely offline, which keeps
   tests fast and CI happy.

The dedup state is bounded: only the last ``max_history`` questions are
kept, so a long meeting doesn't grow memory or per-question comparison
cost without limit.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.config import get_settings

if TYPE_CHECKING:
    from openai import AsyncOpenAI

logger = logging.getLogger(__name__)


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b, strict=True):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / ((na**0.5) * (nb**0.5))


_openai_client: "AsyncOpenAI | None" = None
_openai_client_attempted = False


def _get_openai_client() -> "AsyncOpenAI | None":
    """Lazily build the OpenAI client once per process.

    Returns ``None`` (and remembers it) if the key is missing or the SDK
    is not importable, so subsequent calls don't keep retrying.
    """
    global _openai_client, _openai_client_attempted
    if _openai_client_attempted:
        return _openai_client
    _openai_client_attempted = True
    key = get_settings().openai_api_key
    if not key:
        return None
    try:
        from openai import AsyncOpenAI
    except ImportError:
        logger.warning("openai package not importable; dedup falls back to Jaccard.")
        return None
    _openai_client = AsyncOpenAI(api_key=key)
    return _openai_client


async def _embed(text: str) -> list[float] | None:
    client = _get_openai_client()
    if client is None:
        return None
    try:
        resp = await client.embeddings.create(
            model="text-embedding-3-small",
            input=text,
        )
    except Exception:
        logger.exception("Embedding call failed; falling back to Jaccard for this question.")
        return None
    return list(resp.data[0].embedding)


class QuestionDedup:
    """Tracks already-emitted clarification questions across orchestrator passes.

    Construct one per meeting/session. Call :meth:`is_novel` for each
    incoming question; the dedup remembers accepted questions internally,
    so repeat calls with the same (or near-duplicate) text return False.
    """

    def __init__(
        self,
        embedding_threshold: float = 0.85,
        jaccard_threshold: float = 0.7,
        max_history: int = 64,
    ) -> None:
        self.embedding_threshold = embedding_threshold
        self.jaccard_threshold = jaccard_threshold
        self.max_history = max_history
        self._embeddings: list[list[float]] = []
        self._token_sets: list[set[str]] = []

    async def is_novel(self, question: str) -> bool:
        normalized = _normalize(question)
        if not normalized:
            return False

        emb = await _embed(question)

        if emb is not None:
            for existing in self._embeddings:
                if _cosine(emb, existing) >= self.embedding_threshold:
                    return False
            self._remember(normalized, embedding=emb)
            return True

        new_tokens = set(normalized.split())
        for existing in self._token_sets:
            if _jaccard(new_tokens, existing) >= self.jaccard_threshold:
                return False
        self._remember(normalized, embedding=None)
        return True

    def _remember(self, normalized: str, *, embedding: list[float] | None) -> None:
        self._token_sets.append(set(normalized.split()))
        if len(self._token_sets) > self.max_history:
            self._token_sets.pop(0)
        if embedding is not None:
            self._embeddings.append(embedding)
            if len(self._embeddings) > self.max_history:
                self._embeddings.pop(0)

    def __len__(self) -> int:
        return len(self._token_sets)
