"""Text embeddings for dedup and vector search.

Kompass uses **local, deterministic** embeddings so only ``ANTHROPIC_API_KEY``
is required for LLM agents. No OpenAI (or other cloud embedding) key is needed.

The vectors are bag-of-words style hash features (L2-normalized). They are
weaker than ``text-embedding-3-small`` for paraphrase detection but sufficient
for clarification dedup and rough document retrieval in a single meeting.
"""

from __future__ import annotations

import math

# Keep in sync with vectorstore.VECTOR_SIZE (Qdrant collection dimension).
EMBEDDING_DIM = 1536


def _tokenize(text: str) -> list[str]:
    return [t for t in text.lower().split() if t]


def embed_text(text: str) -> list[float]:
    """Return a fixed-size embedding for ``text`` (sync, no API calls)."""
    vec = [0.0] * EMBEDDING_DIM
    tokens = _tokenize(text)
    if not tokens:
        return vec

    for i, token in enumerate(tokens):
        for salt in range(3):
            idx = hash((token, salt, i)) % EMBEDDING_DIM
            vec[idx] += 1.0

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


async def embed_text_async(text: str) -> list[float]:
    """Async wrapper for callers that already ``await`` an embed step."""
    return embed_text(text)
