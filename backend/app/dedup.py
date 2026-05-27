"""Question deduplication for the streaming Clarifier loop.

The orchestrator runs the Clarifier on a rolling window of transcript
text. Each pass tends to surface a few questions that overlap with what
the previous pass already pushed to the UI. We dedupe at the boundary so
the panel stays stable as the meeting progresses.

Uses local hash embeddings (see ``app.embeddings``) — no OpenAI key required.
Falls back to token-set Jaccard if embedding comparison is inconclusive.
"""

from __future__ import annotations

import logging

from app.embeddings import embed_text_async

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


class QuestionDedup:
    """Tracks already-emitted clarification questions across orchestrator passes."""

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

        emb = await embed_text_async(question)

        for existing in self._embeddings:
            if _cosine(emb, existing) >= self.embedding_threshold:
                return False

        new_tokens = set(normalized.split())
        for existing in self._token_sets:
            if _jaccard(new_tokens, existing) >= self.jaccard_threshold:
                return False

        self._remember(normalized, embedding=emb)
        return True

    def _remember(self, normalized: str, *, embedding: list[float]) -> None:
        self._token_sets.append(set(normalized.split()))
        if len(self._token_sets) > self.max_history:
            self._token_sets.pop(0)
        self._embeddings.append(embedding)
        if len(self._embeddings) > self.max_history:
            self._embeddings.pop(0)

    def __len__(self) -> int:
        return len(self._token_sets)
