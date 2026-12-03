"""Semantic relevance: sentence embeddings and cross-encoder reranking.

A model maps a text to a d-dimensional vector (384 for MiniLM) such that texts with close
meaning get close vectors, even without shared words ("apprentissage automatique" ~ "machine
learning"). Vectors are L2-normalised, so cosine similarity is a dot product.

Backends (optional dependencies: `uv sync --extra semantic`):
- `SentenceTransformerEmbedder`: Transformer run by PyTorch;
- `FastEmbedEmbedder`: the same kind of model exported to ONNX and run by ONNX Runtime (no
  PyTorch: a much lighter install), or static embeddings (Model2Vec: a token -> vector
  table, no neural network at inference time);
- `CrossEncoderReranker`: reads query AND posting together (more precise, much slower);
  applied only to the top K postings of a first-stage ranking.

Models truncate input (128 to 512 tokens). A long posting is therefore split into chunks and
scored by its closest chunk ("max-sim").
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

from hunter_ai.matching.recommend import CandidateProfile, JobPosting

Vector = list[float]
CHUNK_WORDS = 120  # ~160 tokens: within the limits of the tested models
MAX_CHUNKS = 8  # beyond that it is usually legal or company boilerplate


class Embedder(Protocol):
    name: str

    def embed(self, texts: Sequence[str], kind: str) -> list[Vector]:
        """kind = "query" or "passage" (some models, such as E5, distinguish them)."""
        ...


def chunks(text: str, words: int = CHUNK_WORDS, limit: int = MAX_CHUNKS) -> list[str]:
    tokens = text.split()
    if not tokens:
        return [""]
    return [" ".join(tokens[i : i + words]) for i in range(0, len(tokens), words)][:limit]


def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def normalize(v: Sequence[float]) -> Vector:
    # float() first: NumPy returns float32 values, which json cannot serialise.
    values = [float(x) for x in v]
    norm = sum(x * x for x in values) ** 0.5 or 1.0
    return [x / norm for x in values]


class CachedEmbedder:
    """Disk cache of vectors (key = model + kind + text hash). Stores vectors, never text."""

    def __init__(self, inner: Embedder, directory: Path) -> None:
        self.inner = inner
        self.name = inner.name
        self.path = directory / (hashlib.sha256(inner.name.encode()).hexdigest()[:16] + ".json")
        self.cache: dict[str, Vector] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        )

    @staticmethod
    def key(text: str, kind: str) -> str:
        return hashlib.sha256(f"{kind}\0{text}".encode()).hexdigest()[:32]

    def embed(self, texts: Sequence[str], kind: str) -> list[Vector]:
        missing = [t for t in dict.fromkeys(texts) if self.key(t, kind) not in self.cache]
        if missing:
            for text, vec in zip(missing, self.inner.embed(missing, kind), strict=True):
                self.cache[self.key(text, kind)] = vec
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.cache), encoding="utf-8")
        return [self.cache[self.key(t, kind)] for t in texts]


def posting_passages(job: JobPosting, chunked: bool = True) -> list[str]:
    if not chunked:
        return [f"{job.title}. {job.description}"]
    return [f"{job.title}. {c}" for c in chunks(job.description)]


def semantic_scores(
    embedder: Embedder, query: str, jobs: Sequence[JobPosting], chunked: bool = True
) -> list[float]:
    """Max cosine between the query and each posting's chunks."""
    q = embedder.embed([query], "query")[0]
    pieces: list[str] = []
    owner: list[int] = []
    for i, job in enumerate(jobs):
        texts = posting_passages(job, chunked)
        pieces.extend(texts)
        owner.extend([i] * len(texts))
    best = [-1.0] * len(jobs)
    for i, vec in zip(owner, embedder.embed(pieces, "passage"), strict=True):
        best[i] = max(best[i], dot(q, vec))
    return best


def semantic_query(profile: CandidateProfile) -> str:
    """Short query: a model that truncates at 128 tokens must see the essentials."""
    return (
        f"Internship in {', '.join(profile.preferred_domains)}. "
        f"Skills: {', '.join(profile.skills)}. {profile.summary[:400]}"
    )


# ------------------------------------------------------------------ implementations


class SentenceTransformerEmbedder:
    """PyTorch backend. `prefixes`: E5 expects "query: " / "passage: " before texts."""

    def __init__(self, model: str, prefixes: tuple[str, str] = ("", "")) -> None:
        from sentence_transformers import SentenceTransformer

        self.name = f"st:{model}"
        self.model: Any = SentenceTransformer(model, device="cpu")
        self.prefixes = prefixes

    def embed(self, texts: Sequence[str], kind: str) -> list[Vector]:
        prefix = self.prefixes[0] if kind == "query" else self.prefixes[1]
        vecs = self.model.encode(
            [prefix + t for t in texts], batch_size=32, normalize_embeddings=True
        )
        return [[float(x) for x in v] for v in vecs]


class FastEmbedEmbedder:
    """ONNX Runtime backend (quantised Transformers or static embeddings)."""

    def __init__(self, model: str, prefixes: tuple[str, str] = ("", "")) -> None:
        from fastembed import TextEmbedding

        self.name = f"onnx:{model}"
        self.model: Any = TextEmbedding(model_name=model)
        self.prefixes = prefixes

    def embed(self, texts: Sequence[str], kind: str) -> list[Vector]:
        prefix = self.prefixes[0] if kind == "query" else self.prefixes[1]
        return [normalize(v) for v in self.model.embed([prefix + t for t in texts])]


class CrossEncoderReranker:
    def __init__(self, model: str) -> None:
        from sentence_transformers import CrossEncoder

        self.name = f"ce:{model}"
        self.model: Any = CrossEncoder(model, device="cpu", max_length=512)

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        return [float(s) for s in self.model.predict([(query, t) for t in texts])]


def rerank(
    first_stage: Sequence[float],
    jobs: Sequence[JobPosting],
    query: str,
    score_pairs: Callable[[str, Sequence[str]], list[float]],
    top_k: int = 50,
) -> list[float]:
    """Rerank the first-stage top_k; the others keep their order, below the head."""
    order = sorted(range(len(jobs)), key=lambda i: (-first_stage[i], i))
    head = order[:top_k]
    ce = score_pairs(query, [f"{jobs[i].title}. {jobs[i].description[:2000]}" for i in head])
    out = [0.0] * len(jobs)
    for rank, i in enumerate(order[top_k:]):
        out[i] = -1e6 - rank  # always below the head, order preserved
    lo = min(ce) if ce else 0.0
    for i, s in zip(head, ce, strict=True):
        out[i] = s - lo  # >= 0: always above the tail
    return out
