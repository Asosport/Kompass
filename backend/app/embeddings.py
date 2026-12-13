"""Local text embeddings, no API key.

Two backends:

- ``fastembed`` (default when installed): BAAI/bge-small-en-v1.5 through
  ONNX Runtime, 384 dimensions, semantic. "How will we measure success?"
  and "What is the success metric?" score about 0.9; unrelated questions
  about 0.55. The model (~130 MB) downloads on first use.
- ``hash``: signed feature hashing over word unigrams and bigrams with
  blake2b (stable across processes, unlike ``hash()``). Lexical only, but
  has no dependencies and no download. Used when fastembed is missing or
  fails to load, and in tests.

Both are CPU work: call them from a worker thread on hot paths.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from collections.abc import Callable, Sequence
from itertools import pairwise

from app.config import get_settings

logger = logging.getLogger(__name__)

HASH_DIM = 1024

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_STOPWORDS = frozenset(
    "a an the and or but of to in on for with at by from is are was were be been "
    "it this that these those we you they i he she do does did can could would "
    "should will shall may might our your their its as so if then than".split()
)

# Cosine above which two clarification questions count as duplicates.
DUPLICATE_THRESHOLD = {"fastembed": 0.82, "hash": 0.8}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _bucket(feature: str) -> tuple[int, float]:
    value = int.from_bytes(hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest(), "big")
    return value % HASH_DIM, (1.0 if (value >> 63) & 1 else -1.0)


def _normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm > 0 else vec


def hash_embed(text: str) -> list[float]:
    vec = [0.0] * HASH_DIM
    tokens = tokenize(text)
    if not tokens:
        return vec
    features = [(t, 1.0) for t in tokens] + [(f"{a} {b}", 0.5) for a, b in pairwise(tokens)]
    for feature, weight in features:
        index, sign = _bucket(feature)
        vec[index] += sign * weight
    return _normalise(vec)


class _Backend:
    def __init__(self, name: str, dim: int, embed_many: Callable[[Sequence[str]], list[list[float]]]):
        self.name = name
        self.dim = dim
        self.embed_many = embed_many


def _hash_backend() -> _Backend:
    return _Backend("hash", HASH_DIM, lambda texts: [hash_embed(t) for t in texts])


def _fastembed_backend() -> _Backend:
    from fastembed import TextEmbedding

    model = TextEmbedding(get_settings().fastembed_model)

    def embed_many(texts: Sequence[str]) -> list[list[float]]:
        return [_normalise([float(x) for x in v]) for v in model.embed(list(texts))]

    dim = len(embed_many(["probe"])[0])
    return _Backend("fastembed", dim, embed_many)


_backend: _Backend | None = None
_lock = threading.Lock()


def _load() -> _Backend:
    global _backend
    with _lock:
        if _backend is not None:
            return _backend
        choice = get_settings().embedding_backend
        if choice in ("auto", "fastembed"):
            try:
                _backend = _fastembed_backend()
                model = get_settings().fastembed_model
                logger.info("Embeddings: fastembed (%s, %d dims).", model, _backend.dim)
                return _backend
            except Exception:
                if choice == "fastembed":
                    raise
                logger.warning("fastembed unavailable; using hash embeddings.", exc_info=True)
        _backend = _hash_backend()
        logger.info("Embeddings: hash (%d dims, lexical).", _backend.dim)
        return _backend


def active_backend() -> str:
    """Load the backend if needed (may download a model) and return its name."""
    return _load().name


def backend_name() -> str:
    """The loaded backend's name, without loading anything."""
    return _backend.name if _backend is not None else "not loaded"


def embedding_dim() -> int:
    return _load().dim


def duplicate_threshold() -> float:
    return DUPLICATE_THRESHOLD[_load().name]


def embed_many(texts: Sequence[str]) -> list[list[float]]:
    return _load().embed_many(texts) if texts else []


def embed_text(text: str) -> list[float]:
    return embed_many([text])[0]


def use_backend_for_tests(name: str) -> None:
    global _backend
    with _lock:
        _backend = _hash_backend() if name == "hash" else _fastembed_backend()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
