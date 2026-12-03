"""Explainable recommendations: score 0-100, per-component breakdown, matched and missing
skills, quoted eligibility issues, readable explanation, confidence level.

Components (each in [0, 1], or None when the posting does not allow computing it):
- relevance: lexical closeness between profile and posting (BM25 + TF-IDF fusion, or any
  externally supplied relevance such as embeddings), min-max rescaled within the ranked
  batch. It is RELATIVE to the batch, not absolute;
- skills: number of the user's skills cited by the posting, capped at SKILLS_SATURATION
  (a skill being learned counts half). A first version used "share of the posting's skills
  the user has"; it carried no signal (ROC AUC 0.49) because it penalised detailed postings
  that list 15 technologies;
- domain: 1 if the title names a preferred domain, 0 if it names an avoided one;
- eligibility: share of the known checks that are "ok".
Score = weighted mean of the known components (weights renormalised). A "hard" written
incompatibility caps the score at ISSUE_CAP: good skills cannot compensate for it.
Confidence = share of the information actually found in the posting.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from hunter_ai.matching.constraints import Check, Constraints, run_checks
from hunter_ai.matching.retrieval import BM25Index, TfidfIndex, hybrid, minmax
from hunter_ai.matching.skills import extract_skills, normalize_skills
from hunter_ai.matching.text import fold, tokenize

WEIGHTS: dict[str, float] = {"relevance": 0.35, "skills": 0.30, "domain": 0.15, "eligibility": 0.20}
ISSUE_CAP = 40
SKILLS_SATURATION = 3
Confidence = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class CandidateProfile:
    user_id: str
    summary: str  # free text written by the user or extracted from their resume
    skills: tuple[str, ...]
    learning_skills: tuple[str, ...]
    preferred_domains: tuple[str, ...]
    avoided_domains: tuple[str, ...]
    constraints: Constraints
    # Terms learnt from the user's feedback (see `matching.feedback`): appended to the query.
    feedback_terms: tuple[str, ...] = ()

    def query_text(self) -> str:
        return " ".join(
            [
                self.summary,
                *self.preferred_domains,
                *self.skills,
                *self.learning_skills,
                *self.feedback_terms,
            ]
        )


@dataclass(frozen=True)
class JobPosting:
    id: str
    title: str
    company: str
    description: str
    location: str = ""
    country: str | None = None

    def text(self) -> str:
        return f"{self.title}\n{self.company}\n{self.location}\n{self.description}"


@dataclass(frozen=True)
class Recommendation:
    job_id: str
    score: int
    breakdown: dict[str, float | None]
    matched_skills: list[str]
    learning_skills: list[str]
    missing_skills: list[str]
    checks: list[Check]
    explanation: list[str] = field(default_factory=list)
    confidence: Confidence = "low"
    exact_score: float = 0.0  # unrounded score, used for sorting (two 72s are not equal)

    @property
    def issues(self) -> list[Check]:
        return [c for c in self.checks if c.verdict == "issue"]


def domain_component(title: str, profile: CandidateProfile) -> float | None:
    t = fold(title)
    if any(fold(d) in t for d in profile.avoided_domains):
        return 0.0
    if any(fold(d) in t for d in profile.preferred_domains):
        return 1.0
    return None  # the title says nothing: unknown rather than bad


def skills_component(
    job_skills: Sequence[str], profile: CandidateProfile
) -> tuple[float | None, list[str], list[str], list[str]]:
    have = set(normalize_skills(profile.skills))
    learning = set(normalize_skills(profile.learning_skills)) - have
    matched = [s for s in job_skills if s in have]
    partial = [s for s in job_skills if s in learning]
    missing = [s for s in job_skills if s not in have and s not in learning]
    if not job_skills:
        return None, matched, partial, missing
    used = len(matched) + 0.5 * len(partial)
    return min(1.0, used / SKILLS_SATURATION), matched, partial, missing


def eligibility_component(checks: Sequence[Check]) -> float | None:
    known = [c for c in checks if c.verdict != "unknown"]
    if not known:
        return None
    return sum(c.verdict == "ok" for c in known) / len(known)


def confidence_level(breakdown: dict[str, float | None], checks: Sequence[Check]) -> Confidence:
    facts = list(breakdown.values()) + [c.verdict != "unknown" or None for c in checks]
    ratio = sum(v is not None for v in facts) / len(facts)
    if ratio >= 0.7:
        return "high"
    return "medium" if ratio >= 0.45 else "low"


def explain(
    breakdown: dict[str, float | None],
    matched: list[str],
    partial: list[str],
    missing: list[str],
    checks: Sequence[Check],
) -> list[str]:
    lines: list[str] = []
    if matched:
        lines.append(f"Matches your skills: {', '.join(matched)}.")
    if partial:
        lines.append(f"Uses skills you are learning: {', '.join(partial)}.")
    if missing:
        lines.append(f"Asks for skills not in your profile: {', '.join(missing)}.")
    if breakdown["skills"] is None:
        lines.append("The posting names no recognizable skill: skill fit unknown.")
    if breakdown["domain"] == 1.0:
        lines.append("The title matches one of your preferred domains.")
    elif breakdown["domain"] == 0.0:
        lines.append("The title matches a domain you want to avoid.")
    for c in checks:
        if c.verdict == "issue":
            lines.append(
                f"Possible eligibility issue ({c.name}): {c.detail}. Quote: “{c.evidence}”"
                if c.evidence
                else f"Possible eligibility issue ({c.name}): {c.detail}."
            )
    unknown = [c.name.replace("_", " ") for c in checks if c.verdict == "unknown"]
    if unknown:
        lines.append(f"Not stated in the posting, to verify: {', '.join(unknown)}.")
    return lines


@lru_cache(maxsize=8192)
def _job_tokens(text: str) -> list[str]:
    # Cached by posting text; callers only read the list (BM25 / TF-IDF build new dicts).
    return tokenize(text)


def warm_text_caches(jobs: Sequence[JobPosting]) -> None:
    """Run the user-independent text analysis of these postings once, so that the first
    recommendation request after a start does not pay for it (see constraints.TEXT_CACHE)."""
    from hunter_ai.matching import constraints as k

    for job in jobs:
        text = job.title + "\n" + job.description
        extract_skills(text)
        _job_tokens(job.text())
        for analyse in (
            k.duration_mention,
            k.start_mention,
            k.final_year_requirement,
            k.degree_requirement,
            k.language_requirements,
            k.no_sponsorship_sentence,
        ):
            analyse(text)


def lexical_relevance(
    profile: CandidateProfile, jobs: Sequence[JobPosting], alpha: float = 0.5
) -> list[float]:
    """Min-max fusion of BM25 and TF-IDF, in [0, 1] (relative to the batch)."""
    docs = [_job_tokens(j.text()) for j in jobs]
    query = tokenize(profile.query_text())
    return hybrid(BM25Index(docs).scores(query), TfidfIndex(docs).scores(query), alpha)


def recommend(
    profile: CandidateProfile,
    jobs: Sequence[JobPosting],
    alpha: float = 0.5,
    weights: Mapping[str, float] = WEIGHTS,
    cap_issues: bool = True,
    relevance: Sequence[float] | None = None,
) -> list[Recommendation]:
    """Rank postings for one user, best first.

    `relevance` lets the caller supply another relevance signal (semantic, hybrid...); it is
    min-max rescaled. `weights` and `cap_issues` exist for ablation studies: a component with
    weight 0 has no effect at all."""
    if not jobs:
        return []
    if relevance is None:
        relevance = lexical_relevance(profile, jobs, alpha)
    elif len(relevance) != len(jobs):
        raise ValueError("relevance: one value per posting")
    else:
        relevance = minmax(relevance)
    out: list[Recommendation] = []
    for job, rel in zip(jobs, relevance, strict=True):
        job_skills = extract_skills(job.title + "\n" + job.description)
        skills, matched, partial, missing = skills_component(job_skills, profile)
        checks = run_checks(job.title + "\n" + job.description, job.country, profile.constraints)
        breakdown: dict[str, float | None] = {
            # A batch of one posting has no reference point: relevance unknown.
            "relevance": rel if len(jobs) > 1 else None,
            "skills": skills,
            "domain": domain_component(job.title, profile),
            "eligibility": eligibility_component(checks),
        }
        known = {k: v for k, v in breakdown.items() if v is not None and weights.get(k, 0) > 0}
        total_w = sum(weights[k] for k in known)
        exact = 100 * sum(weights[k] * v for k, v in known.items()) / total_w if known else 0.0
        if cap_issues and any(c.verdict == "issue" and c.hard for c in checks):
            exact = min(exact, float(ISSUE_CAP))
        out.append(
            Recommendation(
                job_id=job.id,
                score=round(exact),
                exact_score=exact,
                breakdown=breakdown,
                matched_skills=matched,
                learning_skills=partial,
                missing_skills=missing,
                checks=checks,
                explanation=explain(breakdown, matched, partial, missing, checks),
                confidence=confidence_level(breakdown, checks),
            )
        )
    out.sort(key=lambda r: -r.exact_score)
    return out
