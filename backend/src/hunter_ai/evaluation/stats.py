"""Ranking metrics on graded judgments, with bootstrap confidence intervals.

Judgments: one gain per posting. 2 = relevant, 1 = partially relevant, 0 = not relevant
("uncertain" judgments are removed beforehand). For binary metrics (P@K, R@K, MRR, AUC) only
gain 2 counts as positive; NDCG uses graded gains with DCG = Σ (2^gain − 1) / log2(rank + 1).
AUC ignores partially relevant postings.

Bootstrap (Efron): draw N postings WITH replacement among the N judged ones, recompute the
metric, 1,000 times; the 95% interval lies between the 2.5th and 97.5th percentiles.
PAIRED bootstrap: the same draw is used for both methods being compared, which cancels the
shared noise (an easy posting helps both); we look at the difference A − B.
p ≈ share of draws where the difference is ≤ 0 (one-sided test "A is better than B").
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

Metric = Callable[[Sequence[float]], float | None]  # ranked gains -> value
POSITIVE = 2.0


class Ranking(list[float]):
    """Gains in ranking order, plus which positions share the same score (`tie_groups`:
    one group number per position, equal numbers = tied). Top-k metrics read only the
    gains; AUC uses the groups to count a tied (positive, negative) pair as one half."""

    tie_groups: list[int]


def ranked(
    scores: Sequence[float], gains: Sequence[float], keys: Sequence[int] | None = None
) -> Ranking:
    """Gains in ranking order: descending score, ties broken by `keys` (default: position).

    The bootstrap passes the ORIGINAL index of each drawn posting as its key, so ties are
    broken the same way in every draw as on the full set. (Breaking them by position in
    the draw, which is random, made the intervals of tie-heavy methods inconsistent with
    their point estimate.)"""
    k = keys if keys is not None else range(len(scores))
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], k[i]))
    out = Ranking(gains[i] for i in order)
    groups: list[int] = []
    for pos, i in enumerate(order):
        same = pos > 0 and scores[i] == scores[order[pos - 1]]
        groups.append(groups[-1] if same else pos)
    out.tie_groups = groups
    return out


def precision_at(k: int) -> Metric:
    if k <= 0:
        raise ValueError("k must be > 0")
    return lambda g: sum(x >= POSITIVE for x in g[:k]) / k


def recall_at(k: int) -> Metric:
    def m(g: Sequence[float]) -> float | None:
        total = sum(x >= POSITIVE for x in g)
        return sum(x >= POSITIVE for x in g[:k]) / total if total else None

    return m


def ndcg_at(k: int) -> Metric:
    def m(g: Sequence[float]) -> float | None:
        dcg = sum((2**x - 1) / math.log2(i + 2) for i, x in enumerate(g[:k]))
        ideal = sum(
            (2**x - 1) / math.log2(i + 2) for i, x in enumerate(sorted(g, reverse=True)[:k])
        )
        return dcg / ideal if ideal else None

    return m


def mrr(g: Sequence[float]) -> float | None:
    return next((1 / (i + 1) for i, x in enumerate(g) if x >= POSITIVE), 0.0)


def auc(g: Sequence[float]) -> float | None:
    """ROC AUC by pair counting (Mann-Whitney U): share of (positive, negative) pairs where
    the positive is ranked above; a pair with EQUAL scores counts 1/2 (needs a `Ranking`;
    a plain list is taken as having no ties). None when a class is missing."""
    groups = g.tie_groups if isinstance(g, Ranking) else list(range(len(g)))
    good = 0.0
    negatives_below = n_pos = n_neg = 0
    pos = len(g)
    while pos > 0:  # walk tie groups from worst to best
        start = groups[pos - 1]
        group = g[start:pos]
        p = sum(x >= POSITIVE for x in group)
        n = sum(x == 0 for x in group)
        good += p * negatives_below + 0.5 * p * n
        negatives_below += n
        n_pos += p
        n_neg += n
        pos = start
    return good / (n_pos * n_neg) if n_pos and n_neg else None


METRICS: dict[str, Metric] = {
    "P@10": precision_at(10),
    "R@20": recall_at(20),
    "NDCG@10": ndcg_at(10),
    "MRR": mrr,
    "AUC": auc,
}


@dataclass(frozen=True)
class Estimate:
    value: float | None
    low: float | None
    high: float | None


@dataclass(frozen=True)
class Comparison:
    diff: float | None  # A − B on the full set
    low: float | None
    high: float | None
    p_not_better: float | None  # share of draws where A − B <= 0


def _percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _resamples(n: int, runs: int, seed: int) -> list[list[int]]:
    rng = random.Random(seed)  # noqa: S311 (reproducible resampling, not cryptography)
    return [[rng.randrange(n) for _ in range(n)] for _ in range(runs)]


def bootstrap(
    scores: Sequence[float],
    gains: Sequence[float],
    metric: Metric,
    runs: int = 1000,
    seed: int = 0,
) -> Estimate:
    value = metric(ranked(scores, gains))
    values = []
    for idx in _resamples(len(gains), runs, seed):
        v = metric(ranked([scores[i] for i in idx], [gains[i] for i in idx], idx))
        if v is not None:
            values.append(v)
    if not values:
        return Estimate(value, None, None)
    return Estimate(value, _percentile(values, 0.025), _percentile(values, 0.975))


def paired_bootstrap(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    gains: Sequence[float],
    metric: Metric,
    runs: int = 1000,
    seed: int = 0,
) -> Comparison:
    a, b = metric(ranked(scores_a, gains)), metric(ranked(scores_b, gains))
    diff = None if a is None or b is None else a - b
    diffs = []
    for idx in _resamples(len(gains), runs, seed):
        g = [gains[i] for i in idx]
        va = metric(ranked([scores_a[i] for i in idx], g, idx))
        vb = metric(ranked([scores_b[i] for i in idx], g, idx))
        if va is not None and vb is not None:
            diffs.append(va - vb)
    if not diffs:
        return Comparison(diff, None, None, None)
    return Comparison(
        diff,
        _percentile(diffs, 0.025),
        _percentile(diffs, 0.975),
        sum(d <= 0 for d in diffs) / len(diffs),
    )


def evaluate(
    methods: Mapping[str, Sequence[float]],
    gains: Sequence[float],
    runs: int = 1000,
    seed: int = 0,
) -> dict[str, dict[str, Estimate]]:
    """All metrics for all methods with 95% intervals: one sort per draw and method instead
    of one per metric (same draws, same results as calling `bootstrap` metric by metric)."""
    samples = _resamples(len(gains), runs, seed)
    out: dict[str, dict[str, Estimate]] = {}
    for name, scores in methods.items():
        full = ranked(scores, gains)
        per_metric: dict[str, list[float]] = {m: [] for m in METRICS}
        for idx in samples:
            g = ranked([scores[i] for i in idx], [gains[i] for i in idx], idx)
            for m, fn in METRICS.items():
                if (v := fn(g)) is not None:
                    per_metric[m].append(v)
        out[name] = {
            m: Estimate(
                fn(full),
                _percentile(per_metric[m], 0.025) if per_metric[m] else None,
                _percentile(per_metric[m], 0.975) if per_metric[m] else None,
            )
            for m, fn in METRICS.items()
        }
    return out
