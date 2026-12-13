"""Question deduplication across streaming Clarifier rounds.

Each round re-reads the recent transcript and tends to resurface questions
the panel already shows. A question counts as a duplicate when its
embedding cosine or its token-set Jaccard overlap with any earlier question
crosses the threshold.
"""

from __future__ import annotations

from app import embeddings
from app.embeddings import cosine, tokenize


def _jaccard(a: set[str], b: set[str]) -> float:
    union = a | b
    if not union:
        return 1.0
    return len(a & b) / len(union)


class QuestionDedup:
    def __init__(
        self,
        embedding_threshold: float | None = None,
        jaccard_threshold: float = 0.6,
        max_history: int = 128,
    ) -> None:
        self.embedding_threshold = embedding_threshold or embeddings.duplicate_threshold()
        self.jaccard_threshold = jaccard_threshold
        self.max_history = max_history
        self._questions: list[str] = []
        self._embeddings: list[list[float]] = []
        self._token_sets: list[set[str]] = []

    def is_novel(self, question: str) -> bool:
        """Return True and remember ``question`` if it is not a near-duplicate."""
        tokens = set(tokenize(question))
        if not tokens:
            return False
        emb = embeddings.embed_text(question)
        for existing_emb, existing_tokens in zip(self._embeddings, self._token_sets, strict=True):
            if cosine(emb, existing_emb) >= self.embedding_threshold:
                return False
            if _jaccard(tokens, existing_tokens) >= self.jaccard_threshold:
                return False
        self._questions.append(question)
        self._embeddings.append(emb)
        self._token_sets.append(tokens)
        if len(self._questions) > self.max_history:
            self._questions.pop(0)
            self._embeddings.pop(0)
            self._token_sets.pop(0)
        return True

    @property
    def questions(self) -> list[str]:
        return list(self._questions)

    def __len__(self) -> int:
        return len(self._questions)
