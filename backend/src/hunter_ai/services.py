"""Business logic shared by the API and the CLI: recommendations and analytics.

Kept out of the HTTP layer so that it can be tested and benchmarked directly.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from hunter_ai.core.settings import get_settings
from hunter_ai.db.models import Application, Feedback, Job, Profile
from hunter_ai.ingestion.normalize import company_key
from hunter_ai.matching.constraints import Constraints
from hunter_ai.matching.feedback import rocchio_terms
from hunter_ai.matching.recommend import (
    CandidateProfile,
    JobPosting,
    Recommendation,
    lexical_relevance,
    recommend,
)
from hunter_ai.matching.retrieval import reciprocal_rank_fusion
from hunter_ai.matching.semantic import Embedder, dot, semantic_query

MAX_CANDIDATES = 3000  # most recently seen active jobs scored per request
DEFAULT_START_WINDOW_DAYS = 365


def candidate_profile(profile: Profile, feedback_terms: Sequence[str] = ()) -> CandidateProfile:
    today = date.today()
    earliest = profile.earliest_start or today
    latest = profile.latest_start or (earliest + timedelta(days=DEFAULT_START_WINDOW_DAYS))
    return CandidateProfile(
        user_id=profile.user_id,
        summary=profile.summary,
        skills=tuple(profile.skills),
        learning_skills=tuple(profile.learning_skills),
        preferred_domains=tuple(profile.preferred_domains),
        avoided_domains=tuple(profile.avoided_domains),
        constraints=Constraints(
            earliest_start=earliest,
            latest_start=latest,
            duration_months=(profile.duration_min, profile.duration_max),
            languages=frozenset(lang.lower() for lang in profile.languages),
            target_countries=frozenset(c.upper() for c in profile.target_countries),
            authorized_countries=frozenset(c.upper() for c in profile.authorized_countries),
            final_year=profile.final_year,
            degree_level=profile.degree_level,
        ),
        feedback_terms=tuple(feedback_terms),
    )


def posting(job: Job) -> JobPosting:
    return JobPosting(
        id=job.id,
        title=job.title,
        company=job.company_name,
        description=job.description,
        location=job.location,
        country=job.country,
    )


@dataclass(frozen=True)
class Ranked:
    job: Job
    rec: Recommendation
    feedback: str | None


def warm_caches(db: Session) -> int:
    """Pre-analyse the postings a recommendation request will score (API start-up)."""
    from hunter_ai.matching.recommend import warm_text_caches

    jobs = db.scalars(
        select(Job)
        .where(Job.expired_at.is_(None))
        .order_by(Job.last_seen.desc())
        .limit(MAX_CANDIDATES)
    ).all()
    warm_text_caches([posting(j) for j in jobs])
    return len(jobs)


def recommendations(
    db: Session, profile: Profile, limit: int = 50, country: str | None = None
) -> list[Ranked]:
    """Score every active job for this user. Hidden jobs and blocked companies are removed;
    liked / disliked jobs teach expansion terms (Rocchio) but stay visible with their label."""
    feedback = {
        f.job_id: f.label
        for f in db.scalars(select(Feedback).where(Feedback.user_id == profile.user_id))
    }
    blocked = {company_key(c) for c in profile.blocked_companies}
    query = select(Job).where(Job.expired_at.is_(None))
    if country:
        query = query.where(Job.country == country.upper())
    jobs = [
        j
        for j in db.scalars(query.order_by(Job.last_seen.desc()).limit(MAX_CANDIDATES))
        if feedback.get(j.id) != "hide" and company_key(j.company_name) not in blocked
    ]
    if not jobs:
        return []
    terms = learn_terms(db, profile, feedback)
    candidate = candidate_profile(profile, terms)
    postings = [posting(j) for j in jobs]
    ranked = recommend(candidate, postings, relevance=hybrid_relevance(candidate, jobs, postings))
    by_id = {j.id: j for j in jobs}
    return [Ranked(by_id[r.job_id], r, feedback.get(r.job_id)) for r in ranked[:limit]]


def hybrid_relevance(
    candidate: CandidateProfile, jobs: Sequence[Job], postings: Sequence[JobPosting]
) -> list[float] | None:
    """Optional semantic layer (HUNTER_EMBEDDING_BACKEND=fastembed): RRF of the lexical
    relevance and the cosine with the stored job vectors. Returns None (lexical engine
    only) when disabled or when some job has no vector yet, so that jobs without a vector
    are never silently ranked last."""
    if get_settings().embedding_backend != "fastembed" or any(j.embedding is None for j in jobs):
        return None
    query = _query_embedder().embed([semantic_query(candidate)], "query")[0]
    semantic = [dot(query, j.embedding or []) for j in jobs]
    return reciprocal_rank_fusion(lexical_relevance(candidate, postings), semantic)


@lru_cache(maxsize=1)
def _query_embedder() -> Embedder:
    from hunter_ai.matching.semantic import FastEmbedEmbedder

    return FastEmbedEmbedder(get_settings().embedding_model)


def learn_terms(db: Session, profile: Profile, feedback: dict[str, str]) -> list[str]:
    liked = [k for k, v in feedback.items() if v == "like"]
    if not liked:
        return []
    disliked = [k for k, v in feedback.items() if v in {"dislike", "hide"}]
    jobs = {j.id: j for j in db.scalars(select(Job).where(Job.id.in_(liked + disliked)))}
    ids = [i for i in liked + disliked if i in jobs]
    corpus = [f"{jobs[i].title} {jobs[i].description}" for i in ids]
    n_liked = sum(i in jobs for i in liked)
    return rocchio_terms(
        corpus,
        relevant=list(range(n_liked)),
        irrelevant=list(range(n_liked, len(ids))),
        profile_text=" ".join([profile.summary, *profile.skills, *profile.preferred_domains]),
    )


# ------------------------------------------------------------------ analytics


SENT = {"applied", "screening", "interview", "offer", "accepted", "rejected", "withdrawn"}
RESPONDED = {"screening", "interview", "offer", "accepted", "rejected"}
POSITIVE = {"screening", "interview", "offer", "accepted"}


def _week(d: datetime) -> str:
    year, week, _ = d.isocalendar()
    return f"{year}-W{week:02d}"


def analytics(applications: Sequence[Application]) -> dict[str, object]:
    """Funnel and response metrics computed from the status history (real data only).
    Rates are None when there is nothing to divide by, never a made-up 0%."""
    by_status = Counter(a.status for a in applications)
    sent = [a for a in applications if any(e.status in SENT for e in a.events)]
    responded = [a for a in sent if any(e.status in RESPONDED for e in a.events)]
    positive = [a for a in sent if any(e.status in POSITIVE for e in a.events)]
    delays = []
    for a in responded:
        applied = next((e.at for e in a.events if e.status in SENT), None)
        answer = next((e.at for e in a.events if e.status in RESPONDED), None)
        if applied and answer and answer >= applied:
            delays.append((answer - applied).total_seconds() / 86400)
    per_week = Counter(_week(next(e.at for e in a.events if e.status in SENT)) for a in sent)
    return {
        "total": len(applications),
        "by_status": dict(by_status),
        "sent": len(sent),
        "response_rate": len(responded) / len(sent) if sent else None,
        "positive_rate": len(positive) / len(sent) if sent else None,
        "median_days_to_response": round(statistics.median(delays), 1) if delays else None,
        "applications_per_week": dict(sorted(per_week.items())),
    }


SMALL_COUNT = 5  # counts below this are shown as "<5": no figure can point at one person


def _bucket(n: int) -> int | str:
    return n if n == 0 or n >= SMALL_COUNT else f"<{SMALL_COUNT}"


def usage_stats(db: Session, at: datetime | None = None) -> dict[str, object]:
    """Aggregate usage figures for the operator (`hunter-ai stats`).

    Privacy by construction: computed from the database the service needs anyway, no
    cookies, no addresses, no per-user rows, nothing sent anywhere; small counts are
    bucketed. Profile completeness uses the same four facts as the web app's checklist."""
    from sqlalchemy import func

    from hunter_ai.db.models import Source, User

    at = at or datetime.now(tz=UTC)
    week_ago = at - timedelta(days=7)
    users = db.scalar(select(func.count()).select_from(User)) or 0
    new_users = db.scalar(select(func.count()).where(User.created_at >= week_ago)) or 0
    complete = 0
    for p in db.scalars(select(Profile)):
        if (
            len(p.summary.strip()) >= 40
            and len(p.skills) >= 3
            and (p.earliest_start is not None or p.latest_start is not None)
            and (p.target_countries or p.authorized_countries)
        ):
            complete += 1
    by_status = Counter(db.scalars(select(Application.status)))
    sources = list(db.scalars(select(Source).where(Source.enabled.is_(True))))
    return {
        "users": _bucket(users),
        "new_users_7d": _bucket(new_users),
        "complete_profiles": _bucket(complete),
        "applications_by_status": {k: _bucket(v) for k, v in sorted(by_status.items())},
        "active_jobs": db.scalar(select(func.count()).where(Job.expired_at.is_(None))) or 0,
        "sources_enabled": len(sources),
        "sources_failing": sum(s.consecutive_failures > 0 for s in sources),
    }
