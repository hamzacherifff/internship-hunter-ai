"""Learning from relevance feedback with the Rocchio algorithm (Rocchio, 1971).

When a user marks postings as relevant or irrelevant, the query vector moves towards the
centroid of the relevant postings and away from the centroid of the irrelevant ones:

    q' = α·q + β·mean(relevant vectors) − γ·mean(irrelevant vectors)

Here the original query is the user's profile text. We keep the `top_n` terms with the
largest positive weight in β·mean(rel) − γ·mean(irr) that are not already in the profile,
and append them to the query (`CandidateProfile.feedback_terms`). Term weights are TF-IDF
weights computed on the current corpus, so frequent boilerplate ("team", "experience")
contributes little.

Why terms rather than a learnt model: with a handful of judgments per user, a supervised
model overfits; query expansion is transparent (the UI can show "learnt from your feedback:
pricing, derivatives") and reversible (delete the feedback, the terms disappear).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from hunter_ai.matching.retrieval import TfidfIndex
from hunter_ai.matching.text import tokenize

BETA = 0.75
GAMMA = 0.25
MIN_DOCS_WITH_TERM = 2  # a term seen in a single relevant posting may be noise


def _doc_vectors(index: TfidfIndex, doc_ids: Sequence[int]) -> list[dict[str, float]]:
    vectors: dict[int, dict[str, float]] = {i: {} for i in doc_ids}
    wanted = set(doc_ids)
    for term, postings in index.postings.items():
        for i, w in postings:
            if i in wanted:
                vectors[i][term] = w
    return [vectors[i] for i in doc_ids]


def rocchio_terms(
    corpus: Sequence[str],
    relevant: Sequence[int],
    irrelevant: Sequence[int],
    profile_text: str,
    top_n: int = 8,
) -> list[str]:
    """Expansion terms learnt from feedback. `relevant` / `irrelevant` index into `corpus`."""
    if not relevant:
        return []
    index = TfidfIndex([tokenize(t) for t in corpus])
    centroid: dict[str, float] = defaultdict(float)
    support: dict[str, int] = defaultdict(int)
    for vec in _doc_vectors(index, relevant):
        for t, w in vec.items():
            centroid[t] += BETA * w / len(relevant)
            support[t] += 1
    if irrelevant:
        for vec in _doc_vectors(index, irrelevant):
            for t, w in vec.items():
                centroid[t] -= GAMMA * w / len(irrelevant)
    known = set(tokenize(profile_text))
    min_support = min(MIN_DOCS_WITH_TERM, len(relevant))
    ranked = sorted(
        (
            (w, t)
            for t, w in centroid.items()
            if w > 0 and t not in known and support[t] >= min_support and not t.isdigit()
        ),
        reverse=True,
    )
    return [t for _, t in ranked[:top_n]]
