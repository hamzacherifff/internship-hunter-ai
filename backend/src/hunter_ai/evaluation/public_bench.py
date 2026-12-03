"""Public, reproducible ranking benchmark (proxy task with machine labels).

Why a proxy task: the human-labelled evaluation of the project uses one person's private
search and cannot be published. This benchmark can be re-run by anyone from public data:

1. Corpus: every open job (not only internships) of the boards in `sources/registry.yaml`,
   fetched from the vendors' public APIs by `hunter-ai bench fetch`. The text stays on the
   machine that fetched it (`.bench/`, git-ignored); only a manifest (ids + content hashes)
   is committed, so a later run can tell how much the corpus changed.
2. Queries: synthetic student personas (`benchmarks/personas.yaml`), written for this
   benchmark. They are not real users.
3. Labels: the job *title* is mapped to a job family by fixed rules (`family`), and a
   posting is relevant to a persona if its family is the persona's target (gain 2) or a
   related family (gain 1). These are MACHINE PROXY LABELS, not human judgements: they say
   "this is a data-science job", not "this student would want it".
4. Leakage control: methods never see the title. It is removed from the posting, and its
   exact occurrences are masked in the description. Otherwise a method could score well by
   reading the very words the labels were made from.
5. Split: a stable hash of each posting id puts 20% of postings in a `tune` split and 80%
   in `test`. Nothing in the engine was tuned on either; the tune split exists so that any
   future tuning happens there and results are reported on `test` only.

Metrics: P@10, R@20, NDCG@10, MRR, ROC-AUC per persona with 95% bootstrap intervals; each
method compared with BM25 by paired bootstrap; macro-average over personas.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import time
import tracemalloc
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any

from hunter_ai.evaluation.stats import (
    METRICS,
    Comparison,
    Estimate,
    evaluate,
    ndcg_at,
    paired_bootstrap,
)
from hunter_ai.matching.constraints import Constraints
from hunter_ai.matching.recommend import (
    CandidateProfile,
    JobPosting,
    recommend,
    skills_component,
)
from hunter_ai.matching.retrieval import (
    BM25Index,
    TfidfIndex,
    hybrid,
    reciprocal_rank_fusion,
)
from hunter_ai.matching.semantic import Embedder, chunks, dot, normalize, semantic_query
from hunter_ai.matching.skills import extract_skills
from hunter_ai.matching.text import tokenize

# ------------------------------------------------------------------ labels

# Order matters: the first family whose pattern matches the title wins.
FAMILIES: list[tuple[str, re.Pattern[str]]] = [
    ("quant", re.compile(r"\bquant|\btrad(er|ing)\b|\bderivatives?\b|\bportfolio\b", re.I)),
    (
        "ml",
        re.compile(
            r"machine learning|\bml\b|\bmle\b|\bai\b|artificial intelligence|deep learning|"
            r"\bnlp\b|computer vision|\bllm|research scientist|applied scientist|"
            r"data scien",
            re.I,
        ),
    ),
    (
        "data",
        re.compile(
            r"data engineer|analytics|\bdata analyst|business intelligence|\bbi\b|"
            r"\bdata\b|statistic",
            re.I,
        ),
    ),
    (
        "software",
        re.compile(
            r"software|back.?end|front.?end|full.?stack|developer|\bsre\b|devops|"
            r"platform engineer|infrastructure|mobile|\bios\b|android|security engineer|"
            r"\bengineer",
            re.I,
        ),
    ),
    ("product", re.compile(r"\bproduct\b|design|\bux\b|\bui\b", re.I)),
]
RELATED: dict[str, set[str]] = {
    "ml": {"data"},
    "data": {"ml"},
    "quant": {"ml", "data"},
    "software": set(),
    "product": set(),
}


def family(title: str) -> str:
    for name, pattern in FAMILIES:
        if pattern.search(title):
            return name
    return "other"


def gain(job_family: str, target: str) -> float:
    if job_family == target:
        return 2.0
    return 1.0 if job_family in RELATED.get(target, set()) else 0.0


def split_of(job_id: str) -> str:
    return "tune" if int(hashlib.sha256(job_id.encode()).hexdigest(), 16) % 5 == 0 else "test"


def mask_title(job: JobPosting) -> JobPosting:
    """The posting as methods see it: no title field, title occurrences masked."""
    desc = job.description
    if job.title.strip():
        desc = re.sub(re.escape(job.title.strip()), " ", desc, flags=re.I)
    return JobPosting(id=job.id, title="", company=job.company, description=desc)


# ------------------------------------------------------------------ personas


@dataclass(frozen=True)
class Persona:
    name: str
    target: str  # job family
    summary: str
    skills: tuple[str, ...]
    domains: tuple[str, ...]

    def profile(self) -> CandidateProfile:
        # Neutral constraints: the proxy task is about relevance, not eligibility.
        constraints = Constraints(
            earliest_start=date(2000, 1, 1),
            latest_start=date(2100, 1, 1),
            duration_months=(1, 24),
            languages=frozenset({"english"}),
            target_countries=frozenset(),
            authorized_countries=frozenset(),
        )
        return CandidateProfile(
            user_id=self.name,
            summary=self.summary,
            skills=self.skills,
            learning_skills=(),
            preferred_domains=self.domains,
            avoided_domains=(),
            constraints=constraints,
        )


def load_personas(raw: Sequence[dict[str, Any]]) -> list[Persona]:
    return [
        Persona(
            name=str(p["name"]),
            target=str(p["target"]),
            summary=str(p["summary"]),
            skills=tuple(p.get("skills", [])),
            domains=tuple(p.get("domains", [])),
        )
        for p in raw
    ]


# ------------------------------------------------------------------ methods

Scorer = Callable[[CandidateProfile, Sequence[JobPosting]], list[float]]


def m_tfidf(p: CandidateProfile, jobs: Sequence[JobPosting]) -> list[float]:
    return TfidfIndex([tokenize(j.text()) for j in jobs]).scores(tokenize(p.query_text()))


def m_bm25(p: CandidateProfile, jobs: Sequence[JobPosting]) -> list[float]:
    return BM25Index([tokenize(j.text()) for j in jobs]).scores(tokenize(p.query_text()))


def m_skills(p: CandidateProfile, jobs: Sequence[JobPosting]) -> list[float]:
    return [skills_component(extract_skills(j.description), p)[0] or 0.0 for j in jobs]


def m_lexical(p: CandidateProfile, jobs: Sequence[JobPosting]) -> list[float]:
    return hybrid(m_bm25(p, jobs), m_tfidf(p, jobs))


def m_engine(p: CandidateProfile, jobs: Sequence[JobPosting]) -> list[float]:
    by_id = {r.job_id: r.exact_score for r in recommend(p, jobs)}
    return [by_id[j.id] for j in jobs]


LEXICAL_METHODS: dict[str, Scorer] = {
    "tfidf": m_tfidf,
    "bm25": m_bm25,
    "skill_overlap": m_skills,
    "lexical (bm25+tfidf)": m_lexical,
    "full engine": m_engine,
}


class PooledVectors:
    """Chunk vectors of each posting, embedded once, pooled several ways.

    - max: best chunk (what `semantic_scores` does);
    - mean: mean of the chunk vectors, renormalised (what `hunter-ai embed` stores);
    - first: first chunk only (a model that truncates sees roughly this).
    """

    def __init__(self, embedder: Embedder, jobs: Sequence[JobPosting]) -> None:
        self.embedder = embedder
        pieces: list[str] = []
        owner: list[int] = []
        for i, j in enumerate(jobs):
            texts = chunks(j.description)
            pieces.extend(texts)
            owner.extend([i] * len(texts))
        start = time.perf_counter()
        vecs = embedder.embed(pieces, "passage")
        self.seconds = time.perf_counter() - start
        self.chunk_count = len(pieces)
        self.per_job: list[list[list[float]]] = [[] for _ in jobs]
        for i, v in zip(owner, vecs, strict=True):
            self.per_job[i].append(v)
        self.mean = [
            normalize([sum(c) / len(vs) for c in zip(*vs, strict=True)]) for vs in self.per_job
        ]

    def scores(self, profile: CandidateProfile, pooling: str) -> list[float]:
        q = self.embedder.embed([semantic_query(profile)], "query")[0]
        if pooling == "max":
            return [max(dot(q, v) for v in vs) for vs in self.per_job]
        if pooling == "mean":
            return [dot(q, v) for v in self.mean]
        return [dot(q, vs[0]) for vs in self.per_job]


# ------------------------------------------------------------------ run


@dataclass
class PersonaResult:
    persona: str
    relevant: int
    graded: dict[str, int]
    metrics: dict[str, dict[str, Estimate]]
    vs_bm25: dict[str, Comparison]


@dataclass
class BenchResult:
    split: str
    postings: int
    families: dict[str, int]
    personas: list[PersonaResult]
    timings_ms: dict[str, float]  # mean ms to score the whole split for one persona,
    # index construction and text analysis included (no cache shared between methods)
    index_postings_per_s: float
    lexical_peak_mib: float
    embedding: dict[str, Any]


def run(
    jobs: Sequence[JobPosting],
    personas: Sequence[Persona],
    split: str = "test",
    embedder: Embedder | None = None,
    runs: int = 1000,
    seed: int = 0,
) -> BenchResult:
    selected = [j for j in jobs if split_of(j.id) == split]
    # Shuffle once with a fixed seed: ranking breaks ties by input order, and the corpus is
    # grouped by company, so without this a method with many tied scores (skill overlap)
    # would be scored partly on file order. Found on the first public run (2026-12-03),
    # whose results were discarded.
    # Sorting by id first makes the order independent of how the corpus file was written.
    selected.sort(key=lambda j: j.id)
    random.Random(seed).shuffle(selected)  # noqa: S311 (reproducible order, not security)
    fams = [family(j.title) for j in selected]
    masked = [mask_title(j) for j in selected]

    methods: dict[str, Scorer] = dict(LEXICAL_METHODS)
    embedding: dict[str, Any] = {}
    if embedder is not None:
        pooled = PooledVectors(embedder, masked)
        embedding = {
            "model": embedder.name,
            "chunks": pooled.chunk_count,
            "seconds": round(pooled.seconds, 1),
            "postings_per_s": round(len(masked) / pooled.seconds, 1) if pooled.seconds else None,
        }

        def pooled_method(pooling: str) -> Scorer:
            return lambda p, _js: pooled.scores(p, pooling)

        def fused(pooling: str, base: Scorer) -> Scorer:
            return lambda p, js: reciprocal_rank_fusion(base(p, js), pooled.scores(p, pooling))

        for pooling in ("max", "mean", "first"):
            methods[f"embedding ({pooling} pooling)"] = pooled_method(pooling)
        methods["RRF(bm25, embedding max)"] = fused("max", m_bm25)
        methods["RRF(bm25, embedding mean)"] = fused("mean", m_bm25)
        rrf_max = fused("max", m_lexical)
        methods["full engine + RRF(lexical, embedding max)"] = lambda p, js: _engine_with(
            p, js, rrf_max(p, js)
        )

    # Indexing cost of the lexical engine: tokenise + build both indexes.
    tracemalloc.start()
    start = time.perf_counter()
    docs = [tokenize(j.text()) for j in masked]
    BM25Index(docs)
    TfidfIndex(docs)
    index_s = time.perf_counter() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    timings: dict[str, list[float]] = {m: [] for m in methods}
    results: list[PersonaResult] = []
    for persona in personas:
        profile = persona.profile()
        gains = [gain(f, persona.target) for f in fams]
        scores: dict[str, list[float]] = {}
        for name, fn in methods.items():
            t = time.perf_counter()
            scores[name] = fn(profile, masked)
            timings[name].append((time.perf_counter() - t) * 1000)
        results.append(
            PersonaResult(
                persona=persona.name,
                relevant=sum(g > 0 for g in gains),
                graded={"2": sum(g == 2 for g in gains), "1": sum(g == 1 for g in gains)},
                metrics=evaluate(scores, gains, runs=runs),
                vs_bm25={
                    name: paired_bootstrap(s, scores["bm25"], gains, ndcg_at(10), runs=runs)
                    for name, s in scores.items()
                    if name != "bm25"
                },
            )
        )
    counts: dict[str, int] = {}
    for f in fams:
        counts[f] = counts.get(f, 0) + 1
    return BenchResult(
        split=split,
        postings=len(selected),
        families=dict(sorted(counts.items())),
        personas=results,
        timings_ms={m: round(mean(v), 1) for m, v in timings.items()},
        index_postings_per_s=round(len(masked) / index_s, 1) if index_s else 0.0,
        lexical_peak_mib=round(peak / 2**20, 1),
        embedding=embedding,
    )


def _engine_with(
    p: CandidateProfile, jobs: Sequence[JobPosting], relevance: list[float]
) -> list[float]:
    by_id = {r.job_id: r.exact_score for r in recommend(p, jobs, relevance=relevance)}
    return [by_id[j.id] for j in jobs]


# ------------------------------------------------------------------ report


def _fmt(e: Estimate) -> str:
    if e.value is None:
        return "n/a"
    if e.low is None or e.high is None:
        return f"{e.value:.3f}"
    return f"{e.value:.3f} [{e.low:.2f}, {e.high:.2f}]"


def report(result: BenchResult, manifest_note: str) -> str:
    metrics = list(METRICS)
    methods = list(result.timings_ms)
    lines = [
        "# Public benchmark (machine proxy labels)",
        "",
        "Generated by `hunter-ai bench run`. **Labels are machine proxy labels** (job family",
        "read from the title by fixed rules; methods never see the title), queries are",
        "**synthetic personas**. These numbers measure retrieval of the right *kind* of job;",
        "they are not human relevance judgements. See docs/EVALUATION.md.",
        "",
        f"- Split: `{result.split}`, {result.postings} postings. {manifest_note}",
        f"- Job families in the split: {result.families}",
        "",
        "## Macro-average over personas (point estimates)",
        "",
        "| Method | " + " | ".join(metrics) + " | ms per persona, index included |",
        "|---|" + "---|" * (len(metrics) + 1),
    ]
    for m in methods:
        vals = []
        for k in metrics:
            v = [r.metrics[m][k].value for r in result.personas]
            known = [x for x in v if x is not None]
            vals.append(f"{mean(known):.3f}" if known else "n/a")
        lines.append(f"| {m} | " + " | ".join(vals) + f" | {result.timings_ms[m]} |")
    lines += [
        "",
        "## Per persona (95% bootstrap intervals over postings)",
    ]
    for r in result.personas:
        lines += [
            "",
            f"### {r.persona}",
            "",
            f"Relevant postings: {r.relevant} (gain 2: {r.graded['2']}, gain 1: {r.graded['1']}).",
            "",
            "| Method | " + " | ".join(metrics) + " | NDCG@10 − BM25 [95% CI], P(not better) |",
            "|---|" + "---|" * (len(metrics) + 1),
        ]
        for m in methods:
            cells = [_fmt(r.metrics[m][k]) for k in metrics]
            c = r.vs_bm25.get(m)
            if c is None or c.diff is None:
                cmp = "reference" if m == "bm25" else "n/a"
            elif c.low is None or c.high is None or c.p_not_better is None:
                cmp = f"{c.diff:+.3f}"
            else:
                cmp = f"{c.diff:+.3f} [{c.low:+.2f}, {c.high:+.2f}], {c.p_not_better:.2f}"
            lines.append(f"| {m} | " + " | ".join(cells) + f" | {cmp} |")
    lines += [
        "",
        "## Cost",
        "",
        f"- Lexical indexing (tokenise + BM25 + TF-IDF): {result.index_postings_per_s} "
        f"postings/s, peak Python allocations {result.lexical_peak_mib} MiB (tracemalloc).",
    ]
    if result.embedding:
        e = result.embedding
        lines.append(
            f"- Embeddings `{e['model']}`: {e['chunks']} chunks in {e['seconds']} s "
            f"({e['postings_per_s']} postings/s, CPU)."
        )
    lines.append("")
    return "\n".join(lines)


def manifest_lines(jobs: Sequence[JobPosting]) -> list[str]:
    """One JSON line per posting: id, split, family, content hash. No text."""
    return [
        json.dumps(
            {
                "id": j.id,
                "split": split_of(j.id),
                "family": family(j.title),
                "sha256": hashlib.sha256(j.text().encode()).hexdigest()[:16],
            }
        )
        for j in jobs
    ]


def load_corpus(path: Path) -> list[JobPosting]:
    out = []
    # split("\n"), not splitlines(): posting text can hold U+2028 / U+2029 separators,
    # which json.dumps(ensure_ascii=False) leaves as is and splitlines() would cut on.
    for line in path.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            d = json.loads(line)
            out.append(
                JobPosting(
                    id=d["id"],
                    title=d["title"],
                    company=d["company"],
                    description=d["description"],
                    location=d.get("location", ""),
                    country=d.get("country"),
                )
            )
    return out
