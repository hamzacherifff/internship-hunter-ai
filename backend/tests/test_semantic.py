"""Semantic layer logic, tested with a fake embedder (no model download)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import pytest

from hunter_ai.matching.recommend import JobPosting
from hunter_ai.matching.semantic import CachedEmbedder, chunks, normalize, rerank, semantic_scores


class FakeEmbedder:
    """Vector = presence of 3 words: enough to test the logic without a model."""

    name = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: Sequence[str], kind: str) -> list[list[float]]:
        self.calls += len(texts)
        out = []
        for t in texts:
            v = [float(w in t.lower()) for w in ("python", "sales", "finance")]
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


def test_chunks_and_normalize() -> None:
    assert chunks("") == [""]
    assert chunks("a b c d e", words=2) == ["a b", "c d", "e"]
    assert len(chunks("w " * 5000)) == 8
    assert normalize([3, 4]) == [0.6, 0.8]
    assert normalize([0, 0]) == [0.0, 0.0]


def test_semantic_scores_use_best_chunk_and_cache(tmp_path: Path) -> None:
    fake = FakeEmbedder()
    jobs = [
        JobPosting("a", "Analyst", "c", "Lorem " * 200 + " python"),  # useful word at the end
        JobPosting("b", "Sales", "c", "sales sales"),
    ]
    s = semantic_scores(CachedEmbedder(fake, tmp_path), "python", jobs)
    assert s[0] == pytest.approx(1.0) and s[1] == 0.0
    calls = fake.calls
    semantic_scores(CachedEmbedder(fake, tmp_path), "python", jobs)  # read back from disk
    assert fake.calls == calls


def test_rerank_only_touches_the_head() -> None:
    jobs = [JobPosting(str(i), f"t{i}", "c", "d") for i in range(5)]
    first = [5.0, 4.0, 3.0, 2.0, 1.0]

    def ce(_q: str, texts: Sequence[str]) -> list[float]:
        return [float(len(texts) - i) * (-1 if "t0" in t else 1) for i, t in enumerate(texts)]

    out = rerank(first, jobs, "q", ce, top_k=2)
    order = sorted(range(5), key=lambda i: -out[i])
    assert order[:2] == [1, 0]  # the head is reranked
    assert order[2:] == [2, 3, 4]  # the tail keeps its order, below the head
