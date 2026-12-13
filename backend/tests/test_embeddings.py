from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from app.dedup import QuestionDedup
from app.embeddings import EMBEDDING_DIM, cosine, embed_text

BACKEND = Path(__file__).resolve().parents[1]


def test_vector_is_normalised_and_sized() -> None:
    v = embed_text("What is the success metric for the dashboard?")
    assert len(v) == EMBEDDING_DIM
    assert abs(sum(x * x for x in v) - 1.0) < 1e-9


def test_stable_across_processes() -> None:
    """The old embedding used hash(), which is salted per process."""
    code = (
        "import json; from app.embeddings import embed_text; "
        "print(json.dumps(embed_text('budget for phase one')))"
    )
    outs = []
    for seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, check=True
        )
        outs.append(json.loads(out.stdout))
    assert outs[0] == outs[1] == embed_text("budget for phase one")


def test_word_order_does_not_zero_similarity() -> None:
    a = embed_text("What is the budget for phase one?")
    b = embed_text("For phase one, what is the budget?")
    assert cosine(a, b) > 0.75


def test_unrelated_text_scores_low() -> None:
    a = embed_text("dashboard success metric")
    b = embed_text("weekly status email approval")
    assert cosine(a, b) < 0.2


def test_dedup_catches_rephrasing_but_keeps_new_questions() -> None:
    d = QuestionDedup()
    assert d.is_novel("What is the budget for phase one?")
    assert not d.is_novel("For phase one, what is the budget?")
    assert d.is_novel("Who signs off on the weekly status email?")
    assert len(d) == 2
