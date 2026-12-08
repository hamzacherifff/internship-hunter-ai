"""Database schema (SQLAlchemy 2, typed).

Design notes:
- Jobs are shared by all users; everything personal (profile, resume text, feedback,
  applications) is keyed by `user_id` and deleted with the user (ON DELETE CASCADE).
- A job seen on several sources (an ATS board and an aggregator) is ONE row in `jobs`, with
  one row per source in `job_sources`: that is the cross-source deduplication.
- `jobs.embedding` is a pgvector `vector(384)` on PostgreSQL (nearest-neighbour search in
  SQL) and plain JSON on SQLite (development and unit tests).
- Resumes: only the extracted text is kept, never the uploaded file.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Dialect,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator, TypeEngine

EMBEDDING_DIM = 384


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex


# JSON on SQLite, JSONB (indexable, compact) on PostgreSQL.
Json = JSON().with_variant(JSONB(), "postgresql")


class Embedding(TypeDecorator[list[float]]):
    """pgvector `vector(n)` on PostgreSQL, JSON list elsewhere."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())

    def process_result_value(self, value: Any, dialect: Dialect) -> list[float] | None:
        if value is None:
            return None
        return [float(x) for x in value]  # pgvector returns a NumPy array


class UtcDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetimes on every database. PostgreSQL keeps the zone; SQLite
    drops it, so naive values read back are marked UTC (they were written as UTC)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("naive datetime: use datetime.now(UTC)")
        return value.astimezone(UTC) if value is not None else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class Base(DeclarativeBase):
    pass


# ------------------------------------------------------------------ users and sessions


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)
    # Set when the user opens the confirmation link (or resets their password by e-mail).
    email_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime())

    profile: Mapped[Profile | None] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Session(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


class EmailToken(Base):
    """Single-use token sent by e-mail: confirm the address, or reset the password.

    Like sessions, only the SHA-256 of the token is stored."""

    __tablename__ = "email_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(10))  # "verify" or "reset"
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime())


# ------------------------------------------------------------------ candidate side


class Profile(Base):
    """Everything the matching engine needs about one user (see `CandidateProfile`)."""

    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    summary: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[list[str]] = mapped_column(Json, default=list)
    learning_skills: Mapped[list[str]] = mapped_column(Json, default=list)
    preferred_domains: Mapped[list[str]] = mapped_column(Json, default=list)
    avoided_domains: Mapped[list[str]] = mapped_column(Json, default=list)
    earliest_start: Mapped[date | None] = mapped_column(Date)
    latest_start: Mapped[date | None] = mapped_column(Date)
    duration_min: Mapped[int] = mapped_column(Integer, default=4)
    duration_max: Mapped[int] = mapped_column(Integer, default=6)
    languages: Mapped[list[str]] = mapped_column(Json, default=list)
    target_countries: Mapped[list[str]] = mapped_column(Json, default=list)
    authorized_countries: Mapped[list[str]] = mapped_column(Json, default=list)
    blocked_companies: Mapped[list[str]] = mapped_column(Json, default=list)
    final_year: Mapped[bool] = mapped_column(Boolean, default=False)
    degree_level: Mapped[str | None] = mapped_column(String(10))  # bachelor / master / phd
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)

    user: Mapped[User] = relationship(back_populates="profile")


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    text: Mapped[str] = mapped_column(Text)
    sections: Mapped[dict[str, str]] = mapped_column(Json, default=dict)
    skills: Mapped[list[str]] = mapped_column(Json, default=list)
    uploaded_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)


# ------------------------------------------------------------------ market side


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(200), unique=True)  # normalised name
    name: Mapped[str] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(500))
    country: Mapped[str | None] = mapped_column(String(2))
    is_startup: Mapped[bool] = mapped_column(Boolean, default=False)
    batch: Mapped[str | None] = mapped_column(String(20))  # e.g. accelerator batch
    industries: Mapped[list[str]] = mapped_column(Json, default=list)
    description: Mapped[str] = mapped_column(Text, default="")
    team_size: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(50), default="manual")


class Source(Base):
    """One place jobs are read from (an ATS board, an aggregator query), with its health."""

    __tablename__ = "sources"
    __table_args__ = (UniqueConstraint("kind", "slug"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(30))  # greenhouse, lever, ashby, workable...
    slug: Mapped[str] = mapped_column(String(200))
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    last_ok_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    last_status: Mapped[str] = mapped_column(String(20), default="never")  # ok / error
    last_error: Mapped[str] = mapped_column(String(500), default="")
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_count: Mapped[int] = mapped_column(Integer, default=0)
    last_duration_s: Mapped[float] = mapped_column(Float, default=0.0)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_active", "expired_at", "last_seen"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # Canonical identity across sources: normalised company + title + location.
    canonical_key: Mapped[str] = mapped_column(String(64), unique=True)
    company_id: Mapped[str | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    company_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    location: Mapped[str] = mapped_column(String(300), default="")
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    remote: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str | None] = mapped_column(String(1000))
    posted_at: Mapped[date | None] = mapped_column(Date)
    first_seen: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)
    last_seen: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)
    expired_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    embedding: Mapped[list[float] | None] = mapped_column(Embedding(EMBEDDING_DIM))

    sources: Mapped[list[JobSource]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )


class JobSource(Base):
    __tablename__ = "job_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(300), unique=True)  # "greenhouse:acme:123"
    url: Mapped[str | None] = mapped_column(String(1000))
    last_seen: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)

    job: Mapped[Job] = relationship(back_populates="sources")


# ------------------------------------------------------------------ user activity


class Feedback(Base):
    """Explicit relevance feedback: like / dislike / hide. One current value per job."""

    __tablename__ = "feedback"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)

    events: Mapped[list[ApplicationEvent]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ApplicationEvent.at",
    )


class ApplicationEvent(Base):
    """Status history: the analytics (response rate, time to answer) are computed from it."""

    __tablename__ = "application_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(500), default="")
    at: Mapped[datetime] = mapped_column(UtcDateTime(), default=now)

    application: Mapped[Application] = relationship(back_populates="events")
