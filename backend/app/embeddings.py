"""Local, deterministic text embeddings (no API key, no model download).

Signed feature hashing over word unigrams and bigrams, L2-normalised.
Uses ``blake2b`` rather than Python's built-in ``hash()``: the built-in is
salted per process, which made every vector stored in Qdrant meaningless
after a restart. Word order does not matter for unigrams, so a reordered
sentence still scores high; bigrams add a little phrase sensitivity.

This is lexical similarity, not semantic. It is good enough for
question dedup and keyword-ish document retrieval inside one meeting. Swap
in a sentence-transformer here if you need paraphrase-level matching.
"""

from __future__ import annotations

import hashlib
import math
import re
from itertools import pairwise

# Keep in sync with the Qdrant collection dimension (vectorstore.py reads it).
EMBEDDING_DIM = 1024

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_STOPWORDS = frozenset(
    "a an the and or but of to in on for with at by from is are was were be been "
    "it this that these those we you they i he she do does did can could would "
    "should will shall may might our your their its as so if then than".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _bucket(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    index = value % EMBEDDING_DIM
    sign = 1.0 if (value >> 63) & 1 else -1.0
    return index, sign


def embed_text(text: str) -> list[float]:
    """Return a fixed-size, L2-normalised embedding for ``text``."""
    vec = [0.0] * EMBEDDING_DIM
    tokens = tokenize(text)
    if not tokens:
        return vec

    features = [(t, 1.0) for t in tokens]
    features += [(f"{a} {b}", 0.5) for a, b in pairwise(tokens)]
    for feature, weight in features:
        index, sign = _bucket(feature)
        vec[index] += sign * weight

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
