"""Ranking metrics and bootstrap statistics, checked against hand-computed values."""

from __future__ import annotations

import math
from collections.abc import Sequence

import pytest

from hunter_ai.evaluation.stats import (
    METRICS,
    auc,
    bootstrap,
    evaluate,
    mrr,
    ndcg_at,
    paired_bootstrap,
    precision_at,
    ranked,
    recall_at,
)


def test_graded_metrics_by_hand() -> None:
    g = ranked([0.9, 0.8, 0.7, 0.1], [0, 2, 1, 2])
    assert g == [0, 2, 1, 2]
    assert precision_at(2)(g) == 0.5
    assert recall_at(2)(g) == 0.5
    assert mrr(g) == 0.5
    dcg = 3 / math.log2(3) + 1 / math.log2(4) + 3 / math.log2(5)
    ideal = 3 + 3 / math.log2(3) + 1 / math.log2(4)
    assert ndcg_at(4)(g) == pytest.approx(dcg / ideal)
    # AUC: only the "0" is negative, and it is ranked above both positives.
    assert auc(g) == 0.0
    assert auc([2, 1, 0]) == 1.0
    assert auc([2, 2]) is None  # undefined without a negative
    assert recall_at(5)([0, 0]) is None  # undefined without a positive
    with pytest.raises(ValueError):
        precision_at(0)


def test_bootstrap_interval_contains_point_and_is_reproducible() -> None:
    scores = [float(i) for i in range(100)]
    gains: Sequence[float] = [2.0 if i % 3 == 0 else 0.0 for i in range(100)]
    e = bootstrap(scores, gains, auc, runs=200, seed=1)
    assert e.low is not None and e.high is not None and e.value is not None
    assert e.low <= e.value <= e.high
    assert bootstrap(scores, gains, auc, runs=200, seed=1) == e
    full = evaluate({"m": scores}, gains, runs=200, seed=1)["m"]["AUC"]
    assert full == e  # same draws, same result as the metric-by-metric version


def test_paired_bootstrap_detects_a_clearly_better_method() -> None:
    gains = [2.0] * 30 + [0.0] * 70
    perfect = [1.0] * 30 + [0.0] * 70
    reverse = [0.0] * 30 + [1.0] * 70
    c = paired_bootstrap(perfect, reverse, gains, auc, runs=200)
    assert c.diff == 1.0
    assert c.p_not_better == 0.0
    same = paired_bootstrap(perfect, perfect, gains, auc, runs=200)
    assert same.diff == 0.0 and same.p_not_better == 1.0


def test_auc_counts_tied_pairs_as_half() -> None:
    # One positive and one negative with the same score: a coin flip, AUC 0.5 whatever
    # the order in which they are listed.
    assert auc(ranked([1.0, 1.0], [2, 0])) == 0.5
    assert auc(ranked([1.0, 1.0], [0, 2])) == 0.5
    # Without ties the result is unchanged.
    assert auc(ranked([0.9, 0.5, 0.1], [2, 0, 2])) == 0.5
    assert auc(ranked([0.9, 0.5, 0.1], [2, 2, 0])) == 1.0


def test_bootstrap_breaks_ties_like_the_full_set() -> None:
    # 30 postings tied at the top, the 10 relevant ones listed first: on the full set
    # P@10 = 1. Each draw must break the ties the same way (by original index), so the
    # interval reaches 1; breaking them by position in the draw gave about 0.3.
    scores = [1.0] * 30 + [0.0] * 370
    gains = [2.0] * 10 + [0.0] * 390
    e = bootstrap(scores, gains, METRICS["P@10"], runs=300)
    assert e.value == 1.0
    assert e.high == 1.0, e
