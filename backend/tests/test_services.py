"""Services: optional semantic relevance, analytics edge cases."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from hunter_ai import services
from hunter_ai.core.settings import Settings
from hunter_ai.db.models import Application, ApplicationEvent, Job, Profile, User
from hunter_ai.ingestion.normalize import canonical_key

DIM = 384  # the column is vector(384) on PostgreSQL, which rejects any other size


def vec(*head: float) -> list[float]:
    return [*head, *([0.0] * (DIM - len(head)))]


class FakeEmbedder:
    name = "fake"

    def embed(self, texts: Sequence[str], kind: str) -> list[list[float]]:
        return [vec(1.0) for _ in texts]  # the query points to "finance"


def _jobs(db: Session, vectors: list[list[float] | None]) -> Profile:
    user = User(email="a@example.com", password_hash="x")
    db.add(user)
    db.flush()
    profile = Profile(user_id=user.id, summary="quant", skills=["Python"])
    db.add(profile)
    for i, vec in enumerate(vectors):
        db.add(
            Job(
                canonical_key=canonical_key("C", f"Intern {i}", ""),
                company_name="C",
                title=f"Intern {i}",
                description="Python internship.",
                embedding=vec,
            )
        )
    db.commit()
    return profile


def test_semantic_layer_breaks_lexical_ties_when_enabled(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = _jobs(db, [vec(0.0, 1.0), vec(1.0)])  # identical text, job 1 closer to the query
    monkeypatch.setattr(services, "get_settings", lambda: Settings(embedding_backend="fastembed"))
    monkeypatch.setattr(services, "_query_embedder", FakeEmbedder)
    top = services.recommendations(db, profile)[0]
    assert top.job.title == "Intern 1"


def test_semantic_layer_is_skipped_if_any_vector_is_missing(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = _jobs(db, [vec(1.0), None])
    monkeypatch.setattr(services, "get_settings", lambda: Settings(embedding_backend="fastembed"))
    called = []
    monkeypatch.setattr(services, "_query_embedder", lambda: called.append(1))
    services.recommendations(db, profile)
    assert called == []  # lexical only: no model loaded


def test_analytics_without_data_reports_none_not_zero() -> None:
    out = services.analytics([])
    assert out["sent"] == 0 and out["response_rate"] is None
    saved = Application(company="A", title="B", status="saved")
    saved.events.append(ApplicationEvent(status="saved", at=datetime.now(UTC)))
    assert services.analytics([saved])["response_rate"] is None


def test_analytics_median_delay() -> None:
    t0 = datetime(2026, 11, 2, tzinfo=UTC)
    apps = []
    for days in (2, 4, 9):
        a = Application(company="A", title="B", status="rejected")
        a.events += [
            ApplicationEvent(status="applied", at=t0),
            ApplicationEvent(status="rejected", at=t0 + timedelta(days=days)),
        ]
        apps.append(a)
    out = services.analytics(apps)
    assert out["median_days_to_response"] == 4.0
    assert out["positive_rate"] == 0.0 and out["applications_per_week"] == {"2026-W45": 3}


def test_warm_caches_analyses_active_jobs(db: Session) -> None:
    from hunter_ai.matching import constraints

    _jobs(db, [None, None])
    constraints.no_sponsorship_sentence.cache_clear()
    assert services.warm_caches(db) == 2
    assert constraints.no_sponsorship_sentence.cache_info().currsize >= 1


def test_usage_stats_are_aggregate_and_hide_small_counts(db: Session) -> None:
    from datetime import date

    users = [User(email=f"u{i}@example.com", password_hash="x") for i in range(6)]
    db.add_all(users)
    db.flush()
    db.add(
        Profile(
            user_id=users[0].id,
            summary="Master's student in data science looking for a machine learning internship",
            skills=["Python", "SQL", "Pandas"],
            earliest_start=date(2027, 3, 1),
            target_countries=["FR"],
        )
    )
    db.add(Profile(user_id=users[1].id, summary="short"))
    db.add_all(
        Application(user_id=users[0].id, company="A", title="T", status="applied") for _ in range(5)
    )
    db.commit()
    out = services.usage_stats(db)
    assert out["users"] == 6 and out["new_users_7d"] == 6
    # One complete profile: shown as "<5", like any small count.
    assert out["complete_profiles"] == "<5"
    assert out["applications_by_status"] == {"applied": 5}
    # No e-mail, id or name anywhere in the output.
    text = repr(out)
    assert "@" not in text and users[0].id not in text
