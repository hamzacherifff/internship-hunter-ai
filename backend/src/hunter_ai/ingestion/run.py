"""One ingestion run: fetch every enabled source concurrently, then write to the database.

Per posting:
1. same `external_id` already known -> same job (update it);
2. otherwise same canonical key (company + title + location) -> same job seen on another
   source: a new `JobSource` row is attached to it (cross-source deduplication);
3. otherwise a new job.
Expiration: after a SUCCESSFUL listing, a source's postings that are no longer listed are
detached from their job; a job left with no source is marked expired (kept for history:
applications may reference it). A failed fetch expires nothing.
Safety: a listing that suddenly returns zero postings, when the previous run found
EMPTY_GUARD or more, is treated as suspicious (API change or outage) and expires nothing.
A second empty listing in a row is taken as real: the postings then expire.
Source health (last status, consecutive failures, duration) is stored for the admin view.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from hunter_ai.db.models import Company, Job, JobSource, Source, now
from hunter_ai.ingestion.http import Fetcher, FetchError
from hunter_ai.ingestion.normalize import (
    canonical_key,
    company_key,
    content_hash,
    is_remote,
    looks_like_internship,
    safe_url,
)
from hunter_ai.ingestion.sources import RawJob, fetch_source

EMPTY_GUARD = 5


@dataclass
class SourceReport:
    kind: str
    slug: str
    ok: bool
    error: str = ""
    found: int = 0
    new: int = 0
    updated: int = 0
    merged: int = 0  # attached to a job already known from another source
    expired: int = 0
    seconds: float = 0.0


@dataclass
class IngestReport:
    sources: list[SourceReport] = field(default_factory=list)
    requests: int = 0
    seconds: float = 0.0

    def totals(self) -> dict[str, int]:
        keys = ("found", "new", "updated", "merged", "expired")
        out = {k: sum(getattr(s, k) for s in self.sources) for k in keys}
        out["failed_sources"] = sum(not s.ok for s in self.sources)
        return out


def get_company(db: Session, name: str) -> Company:
    key = company_key(name) or name.lower()
    company = db.scalar(select(Company).where(Company.key == key))
    if company is None:
        company = Company(key=key, name=name, source="ingestion")
        db.add(company)
        db.flush()
    return company


def upsert(db: Session, source: Source, raw: RawJob, at: datetime, rep: SourceReport) -> None:
    link = db.scalar(select(JobSource).where(JobSource.external_id == raw.external_id))
    key = canonical_key(raw.company, raw.title, raw.location)
    digest = content_hash(raw.title, raw.description)
    if link is not None:
        job = link.job
        primary = True
    else:
        found = db.scalar(select(Job).where(Job.canonical_key == key))
        if found is None:
            company = get_company(db, raw.company)
            job = Job(
                canonical_key=key,
                company_id=company.id,
                company_name=raw.company,
                title=raw.title,
                first_seen=at,
            )
            db.add(job)
            rep.new += 1
            primary = True
        else:
            job = found
            rep.merged += 1
            primary = not job.description  # keep the first source's text if it has one
        link = JobSource(job=job, source_id=source.id, external_id=raw.external_id)
        db.add(link)
    if primary:
        if job.content_hash and job.content_hash != digest:
            rep.updated += 1
            job.embedding = None  # text changed: the vector must be recomputed
        job.title = raw.title
        job.location = raw.location
        job.country = raw.country
        job.description = raw.description
        job.url = safe_url(raw.url)
        job.posted_at = raw.posted_at
        job.content_hash = digest
        job.remote = is_remote(raw.title, raw.location)
    link.url = safe_url(raw.url)
    link.last_seen = at
    job.last_seen = at
    job.expired_at = None
    db.flush()


def expire_missing(db: Session, source: Source, seen: set[str], at: datetime) -> int:
    expired = 0
    stale = db.scalars(
        select(JobSource).where(
            JobSource.source_id == source.id, JobSource.external_id.not_in(seen)
        )
    ).all()
    for link in stale:
        job = link.job
        db.delete(link)
        db.flush()
        db.refresh(job)
        if not job.sources and job.expired_at is None:
            job.expired_at = at
            expired += 1
    return expired


def record(db: Session, source: Source, jobs: list[RawJob], at: datetime) -> SourceReport:
    rep = SourceReport(source.kind, source.slug, ok=True, found=len(jobs))
    seen: set[str] = set()
    for raw in jobs:
        if raw.external_id in seen:
            continue
        seen.add(raw.external_id)
        upsert(db, source, raw, at, rep)
    if jobs or source.last_count < EMPTY_GUARD:
        rep.expired = expire_missing(db, source, seen, at)
    else:
        rep.error = f"0 postings (previously {source.last_count}): nothing expired"
    source.last_status = "ok"
    source.last_ok_at = at
    source.last_error = rep.error
    source.consecutive_failures = 0
    source.last_count = len(seen)
    return rep


MAX_FAILURE_BACKOFF = timedelta(hours=24)


def is_due(source: Source, at: datetime, stale_after: timedelta) -> bool:
    """Incremental runs: should this source be fetched now?

    - never fetched: yes;
    - failing: exponential backoff, 1 h after the 1st failure, 2 h after the 2nd... capped
      at 24 h, so a dead board is retried once a day instead of at every run;
    - healthy: only once its data is older than `stale_after` (0 = always)."""
    if not source.enabled:
        return False
    if source.last_run_at is None:
        return True
    if source.consecutive_failures:
        wait = min(timedelta(hours=2 ** (source.consecutive_failures - 1)), MAX_FAILURE_BACKOFF)
        return source.last_run_at + wait <= at
    return source.last_ok_at is None or source.last_ok_at + stale_after <= at


async def ingest(
    db: Session,
    fetcher: Fetcher,
    sources: Sequence[Source],
    title_ok: Callable[[str], bool] = looks_like_internship,
) -> IngestReport:
    report = IngestReport()
    start = time.perf_counter()
    enabled = [s for s in sources if s.enabled]
    names = {s.id: _company_name(db, s) for s in enabled}

    async def one(s: Source) -> tuple[list[RawJob] | FetchError, float]:
        t0 = time.perf_counter()
        try:
            jobs = await fetch_source(fetcher, s.kind, s.slug, names[s.id], title_ok)
            return jobs, time.perf_counter() - t0
        except FetchError as e:
            return e, time.perf_counter() - t0
        except (KeyError, TypeError, AttributeError) as e:  # payload format changed
            return FetchError(s.slug, f"unexpected payload: {type(e).__name__}"), (
                time.perf_counter() - t0
            )

    results = await asyncio.gather(*(one(s) for s in enabled))
    at = now()
    for s, (result, seconds) in zip(enabled, results, strict=True):
        s.last_run_at = at
        s.last_duration_s = round(seconds, 3)
        if isinstance(result, FetchError):
            s.last_status = "error"
            s.last_error = result.reason[:500]
            s.consecutive_failures += 1
            rep = SourceReport(s.kind, s.slug, ok=False, error=result.reason)
        else:
            rep = record(db, s, result, at)
        rep.seconds = s.last_duration_s
        report.sources.append(rep)
    db.commit()
    report.requests = fetcher.requests
    report.seconds = round(time.perf_counter() - start, 3)
    return report


def _company_name(db: Session, source: Source) -> str:
    if source.company_id:
        company = db.get(Company, source.company_id)
        if company is not None:
            return company.name
    return source.slug.replace("-", " ").title()
