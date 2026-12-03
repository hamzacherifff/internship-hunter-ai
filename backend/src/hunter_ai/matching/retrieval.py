"""Lexical retrieval: TF-IDF (cosine) and Okapi BM25, implemented from scratch.

Why by hand rather than scikit-learn or rank-bm25: about a hundred lines, no dependency,
and every formula is readable here.

Notation: N documents, df(t) = number of documents containing term t,
tf(t, d) = occurrences of t in d, |d| = length of d, avgdl = average length.

- TF-IDF: w(t, d) = (1 + ln tf) * idf(t), idf(t) = ln((1 + N) / (1 + df)) + 1,
  L2-normalised vectors; score = cosine between query and document, in [0, 1].
- BM25: score(q, d) = Σ_{t∈q} idf(t) * tf * (k1 + 1) / (tf + k1 * (1 - b + b * |d| / avgdl)),
  idf(t) = ln(1 + (N - df + 0.5) / (df + 0.5)). k1 saturates term frequency (a word repeated
  10 times is not worth 10 times more), b penalises long documents.

Both indexes use an inverted index (term -> documents): only documents that share at least
one term with the query are visited.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence


class TfidfIndex:
    def __init__(self, docs: Sequence[Sequence[str]]) -> None:
        self.n_docs = len(docs)
        df: Counter[str] = Counter()
        for doc in docs:
            df.update(set(doc))
        self.idf = {t: math.log((1 + self.n_docs) / (1 + n)) + 1 for t, n in df.items()}
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i, doc in enumerate(docs):
            weights = {t: (1 + math.log(c)) * self.idf[t] for t, c in Counter(doc).items()}
            norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
            for t, w in weights.items():
                self.postings[t].append((i, w / norm))

    def query_vector(self, query: Sequence[str]) -> dict[str, float]:
        # A term absent from the corpus helps no document: ignore it.
        weights = {
            t: (1 + math.log(c)) * self.idf[t] for t, c in Counter(query).items() if t in self.idf
        }
        norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
        return {t: w / norm for t, w in weights.items()}

    def scores(self, query: Sequence[str]) -> list[float]:
        out = [0.0] * self.n_docs
        for t, qw in self.query_vector(query).items():
            for i, dw in self.postings[t]:
                out[i] += qw * dw
        return out


class BM25Index:
    def __init__(self, docs: Sequence[Sequence[str]], k1: float = 1.5, b: float = 0.75) -> None:
        if k1 < 0 or not 0 <= b <= 1:
            raise ValueError("BM25 needs k1 >= 0 and 0 <= b <= 1")
        self.k1, self.b = k1, b
        self.n_docs = len(docs)
        self.lengths = [len(d) for d in docs]
        self.avgdl = (sum(self.lengths) / self.n_docs) if self.n_docs else 0.0
        df: Counter[str] = Counter()
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, doc in enumerate(docs):
            counts = Counter(doc)
            df.update(counts.keys())
            for t, c in counts.items():
                self.postings[t].append((i, c))
        self.idf = {t: math.log(1 + (self.n_docs - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    def scores(self, query: Sequence[str]) -> list[float]:
        out = [0.0] * self.n_docs
        avgdl = self.avgdl or 1.0
        # Deduplicated query: a term repeated in the profile counts once.
        for t in set(query):
            if t not in self.idf:
                continue
            idf = self.idf[t]
            for i, tf in self.postings[t]:
                norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / avgdl)
                out[i] += idf * tf * (self.k1 + 1) / (tf + norm)
        return out


def minmax(values: Sequence[float]) -> list[float]:
    """Rescale scores to [0, 1]. All equal -> all 0 (none is better)."""
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi - lo < 1e-12:
        return [0.0] * len(values)
    return [(v - lo) / (hi - lo) for v in values]


def hybrid(a: Sequence[float], b: Sequence[float], alpha: float = 0.5) -> list[float]:
    """Linear fusion of two score lists, each min-max rescaled first."""
    if len(a) != len(b):
        raise ValueError("hybrid: lists of different lengths")
    return [alpha * x + (1 - alpha) * y for x, y in zip(minmax(a), minmax(b), strict=True)]


def ranks(scores: Sequence[float]) -> list[int]:
    """Rank of each document (0 = best). Equal scores share the best rank of their group
    ("1224" competition ranking): if ties were broken by position, the order in which the
    database returned the rows would decide, and in RRF that arbitrary rank would outweigh
    the other signal (the bug this replaced)."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    out = [0] * len(scores)
    for r, i in enumerate(order):
        prev = order[r - 1] if r else None
        out[i] = out[prev] if prev is not None and scores[prev] == scores[i] else r
    return out


def reciprocal_rank_fusion(*score_lists: Sequence[float], k: int = 60) -> list[float]:
    """RRF (Cormack et al., 2009): Σ 1 / (k + rank). Insensitive to score scales."""
    if not score_lists:
        return []
    n = len(score_lists[0])
    if any(len(s) != n for s in score_lists):
        raise ValueError("RRF: lists of different lengths")
    fused = [0.0] * n
    for scores in score_lists:
        for i, r in enumerate(ranks(scores)):
            fused[i] += 1 / (k + r + 1)
    return fused
