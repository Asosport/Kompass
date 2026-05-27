from __future__ import annotations

from app.embeddings import EMBEDDING_DIM, embed_text


def test_embed_text_returns_normalized_vector() -> None:
    a = embed_text("What is the success metric for the dashboard?")
    b = embed_text("What is the success metric for the dashboard?")
    assert len(a) == EMBEDDING_DIM
    assert a == b
    norm = sum(x * x for x in a) ** 0.5
    assert abs(norm - 1.0) < 1e-6


def test_embed_text_differs_for_different_strings() -> None:
    a = embed_text("dashboard success metric")
    b = embed_text("weekly status email approval")
    assert a != b
