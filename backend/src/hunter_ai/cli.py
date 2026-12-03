"""Command line: `hunter-ai migrate | import-sources | discover | ingest | embed | serve`."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from hunter_ai.core.settings import get_settings
from hunter_ai.db.models import Company, Job, Source
from hunter_ai.db.session import get_engine
from hunter_ai.ingestion.http import Fetcher, make_client
from hunter_ai.ingestion.normalize import company_key
from hunter_ai.ingestion.run import ingest
from hunter_ai.ingestion.sources import KINDS

BACKEND_DIR = Path(__file__).resolve().parents[2]


class SourceEntry(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    kind: str
    slug: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._-]+$")
    website: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    startup: bool = False
    industries: list[str] = Field(default_factory=list)


def cmd_migrate(_args: argparse.Namespace) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).parent / "db" / "migrations"))
    command.upgrade(cfg, "head")
    print("database schema up to date")


def cmd_import_sources(args: argparse.Namespace) -> None:
    with Session(get_engine()) as db:
        read, added = import_sources(db, Path(args.file))
    print(f"{read} sources read, {added} added")


def import_sources(db: Session, path: Path) -> tuple[int, int]:
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    entries = [SourceEntry.model_validate(item) for item in raw]
    added = 0
    for e in entries:
        if e.kind not in KINDS:
            raise SystemExit(f"unknown kind {e.kind!r} for {e.company} (known: {KINDS})")
        key = company_key(e.company)
        company = db.scalar(select(Company).where(Company.key == key))
        if company is None:
            company = Company(key=key, name=e.company, source="sources-file")
            db.add(company)
        # Only overwrite with values actually given (assigning None would bypass the
        # column defaults of a new row).
        if e.website:
            company.website = e.website
        if e.country:
            company.country = e.country.upper()
        if e.industries:
            company.industries = e.industries
        company.is_startup = e.startup
        db.flush()
        src = db.scalar(select(Source).where(Source.kind == e.kind, Source.slug == e.slug))
        if src is None:
            db.add(Source(kind=e.kind, slug=e.slug, company_id=company.id))
            added += 1
    db.commit()
    return len(entries), added


class Candidate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    country: str = Field(min_length=2, max_length=2)
    sectors: list[str] = Field(default_factory=list)
    slugs: list[str] = Field(default_factory=list)


def cmd_discover(args: argparse.Namespace) -> None:
    """Probe candidate companies on the public ATS APIs; write only boards that answered.

    Boards with identity doubts (see `discover.review_flags`) go to `<out>.review.yaml`
    instead of the registry."""
    from datetime import date

    from hunter_ai.ingestion.discover import PROBE_KINDS, probe, review_flags, slug_candidates

    raw: Any = yaml.safe_load(Path(args.candidates).read_text(encoding="utf-8")) or []
    candidates = [Candidate.model_validate(item) for item in raw]
    settings = get_settings()
    kinds = (*PROBE_KINDS, "smartrecruiters")
    today = date.today().isoformat()

    async def main() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        kept: list[dict[str, Any]] = []
        review: list[dict[str, Any]] = []
        async with make_client(settings.user_agent, settings.ingest_timeout_s) as client:
            # One retry for 429/5xx; 404 (the usual answer here) is never retried.
            fetcher = Fetcher(client, per_host=settings.ingest_per_host, retries=1)
            for c in candidates:
                slugs = list(dict.fromkeys([*c.slugs, *slug_candidates(c.name)]))
                boards = await probe(fetcher, c.name, slugs, kinds)
                for b in boards:
                    flags = review_flags(b, c.country, [o for o in boards if o is not b])
                    entry: dict[str, Any] = {
                        "company": c.name,
                        "kind": b.kind,
                        "slug": b.slug,
                        "country": c.country,
                        "industries": c.sectors,
                        "checked": today,
                        "open_jobs": b.jobs,
                        "internship_titles": b.internships,
                        "home_country_jobs": b.countries.get(c.country.upper(), 0),
                    }
                    if b.vendor_name:
                        entry["vendor_name"] = b.vendor_name
                    if flags:
                        entry["review"] = flags
                        review.append(entry)
                    else:
                        kept.append(entry)
                line = ", ".join(f"{b.kind}:{b.slug} ({b.jobs})" for b in boards) or "-"
                print(f"{c.name:32} {line}", flush=True)
        return kept, review

    kept, review = asyncio.run(main())
    header = (
        "# Generated by `hunter-ai discover` from sources/candidates.yaml. Every board below\n"
        "# answered on its vendor's public API with at least one open job on the `checked`\n"
        "# date, and showed no identity doubt. Counts change daily.\n"
    )
    review_header = (
        "# Boards that answered but may belong to another company of the same name (see\n"
        "# `review`). Not imported by default: check by hand, then move to registry.yaml.\n"
    )
    out = Path(args.out)
    out.write_text(header + yaml.safe_dump(kept, sort_keys=False, allow_unicode=True), "utf-8")
    review_path = out.with_suffix(".review.yaml")
    review_path.write_text(
        review_header + yaml.safe_dump(review, sort_keys=False, allow_unicode=True), "utf-8"
    )
    companies = len({f["company"] for f in kept})
    print(
        f"{len(kept)} boards for {companies} of {len(candidates)} candidates -> {out}; "
        f"{len(review)} to review -> {review_path}"
    )


REPO_DIR = BACKEND_DIR.parent
BENCH_DIR = REPO_DIR / ".bench"  # fetched posting text: local only, git-ignored


def cmd_bench_fetch(args: argparse.Namespace) -> None:
    """Fetch the public benchmark corpus: every open job (not only internships) of the
    registry's boards, at most `--per-board` per board, into .bench/corpus.jsonl."""
    import json

    from hunter_ai.evaluation.public_bench import manifest_lines
    from hunter_ai.ingestion.http import FetchError
    from hunter_ai.ingestion.sources import PARSERS, fetch_source
    from hunter_ai.matching.recommend import JobPosting

    raw: Any = yaml.safe_load(Path(args.registry).read_text(encoding="utf-8")) or []
    boards = [SourceEntry.model_validate(item) for item in raw]
    boards = [b for b in boards if b.kind in PARSERS]  # SmartRecruiters: no bulk text
    settings = get_settings()

    async def main() -> list[JobPosting]:
        jobs: list[JobPosting] = []
        async with make_client(settings.user_agent, settings.ingest_timeout_s) as client:
            fetcher = Fetcher(client, per_host=settings.ingest_per_host)
            for b in boards:
                try:
                    found = await fetch_source(fetcher, b.kind, b.slug, b.company, lambda _t: True)
                except FetchError as e:
                    print(f"ERR {b.kind}:{b.slug} {e}")
                    continue
                kept = [r for r in found if r.description.strip()][: args.per_board]
                jobs += [
                    JobPosting(
                        id=r.external_id,
                        title=r.title,
                        company=r.company,
                        description=r.description,
                        location=r.location,
                        country=r.country,
                    )
                    for r in kept
                ]
                print(f"ok  {b.kind}:{b.slug} {len(kept)}/{len(found)}", flush=True)
        return jobs

    jobs = asyncio.run(main())
    BENCH_DIR.mkdir(exist_ok=True)
    with (BENCH_DIR / "corpus.jsonl").open("w", encoding="utf-8") as f:
        for j in jobs:
            f.write(json.dumps(j.__dict__, ensure_ascii=False) + "\n")
    manifest = REPO_DIR / "benchmarks" / "manifest.jsonl"
    manifest.write_text("\n".join(manifest_lines(jobs)) + "\n", encoding="utf-8")
    print(f"{len(jobs)} postings -> {BENCH_DIR / 'corpus.jsonl'}; manifest -> {manifest}")


def cmd_bench_run(args: argparse.Namespace) -> None:
    from hunter_ai.evaluation.public_bench import load_corpus, load_personas, report, run
    from hunter_ai.matching.semantic import CachedEmbedder, Embedder, FastEmbedEmbedder

    jobs = load_corpus(BENCH_DIR / "corpus.jsonl")
    personas = load_personas(
        yaml.safe_load((REPO_DIR / "benchmarks" / "personas.yaml").read_text(encoding="utf-8"))
    )
    embedder: Embedder | None = None
    if args.embedding_model:
        embedder = CachedEmbedder(FastEmbedEmbedder(args.embedding_model), BENCH_DIR / "embeddings")
    result = run(jobs, personas, split=args.split, embedder=embedder, runs=args.runs)
    note = f"Corpus fetched {args.fetched}." if args.fetched else ""
    out = Path(args.out)
    out.write_text(report(result, note), encoding="utf-8")
    print(f"{result.postings} postings ({args.split}) -> {out}")


def cmd_ingest(args: argparse.Namespace) -> None:
    import json
    from datetime import UTC, datetime, timedelta

    from hunter_ai.ingestion.run import is_due

    settings = get_settings()
    stale = timedelta(
        hours=settings.ingest_stale_hours if args.stale_hours is None else args.stale_hours
    )

    async def main() -> None:
        async with make_client(settings.user_agent, settings.ingest_timeout_s) as client:
            fetcher = Fetcher(
                client,
                per_host=settings.ingest_per_host,
                min_interval_s=settings.ingest_min_interval_s,
            )
            with Session(get_engine()) as db:
                query = select(Source)
                if args.kind:
                    query = query.where(Source.kind == args.kind)
                sources = db.scalars(query).all()
                at = datetime.now(UTC)
                due = [s for s in sources if args.all or is_due(s, at, stale)]
                report = await ingest(db, fetcher, due)
        totals = report.totals()
        if args.json:
            # One JSON object per line: easy to ship to any log store and to grep.
            for s in report.sources:
                print(json.dumps({"event": "source", **s.__dict__}))
            print(
                json.dumps(
                    {
                        "event": "run",
                        "sources": len(sources),
                        "due": len(due),
                        "requests": report.requests,
                        "seconds": report.seconds,
                        **totals,
                    }
                )
            )
            return
        for s in report.sources:
            state = "ok " if s.ok else "ERR"
            print(
                f"{state} {s.kind:16} {s.slug:24} found={s.found:<4} new={s.new:<4} "
                f"merged={s.merged:<3} updated={s.updated:<3} expired={s.expired:<3} "
                f"{s.seconds:.1f}s {s.error}"
            )
        print(
            f"{len(due)} of {len(sources)} sources due | totals: {totals} | "
            f"{report.requests} requests in {report.seconds:.1f}s"
        )

    asyncio.run(main())


def cmd_embed(args: argparse.Namespace) -> None:
    """Compute embeddings for active jobs that have none (optional semantic layer)."""
    from hunter_ai.matching.semantic import FastEmbedEmbedder, posting_passages
    from hunter_ai.services import posting

    settings = get_settings()
    embedder = FastEmbedEmbedder(settings.embedding_model)
    with Session(get_engine()) as db:
        jobs = db.scalars(
            select(Job).where(Job.expired_at.is_(None), Job.embedding.is_(None)).limit(args.limit)
        ).all()
        for i in range(0, len(jobs), 32):
            batch = jobs[i : i + 32]
            # One vector per job: the mean of its chunk vectors, renormalised.
            for job in batch:
                vecs = embedder.embed(posting_passages(posting(job)), "passage")
                mean = [sum(col) / len(vecs) for col in zip(*vecs, strict=True)]
                norm = sum(x * x for x in mean) ** 0.5 or 1.0
                job.embedding = [x / norm for x in mean]
            db.commit()
        print(f"{len(jobs)} jobs embedded with {settings.embedding_model}")


def cmd_stats(_args: argparse.Namespace) -> None:
    from hunter_ai.services import usage_stats

    with Session(get_engine()) as db:
        print(json.dumps(usage_stats(db), indent=2))


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run(
        "hunter_ai.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        # X-Forwarded-For is believed only from these proxies; uvicorn then takes the
        # rightmost address not added by a trusted proxy. See Settings.forwarded_allow_ips.
        proxy_headers=True,
        forwarded_allow_ips=get_settings().forwarded_allow_ips,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="hunter-ai")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="create or upgrade the database schema").set_defaults(
        func=cmd_migrate
    )
    p = sub.add_parser("import-sources", help="add job boards from a YAML file")
    p.add_argument("file")
    p.set_defaults(func=cmd_import_sources)
    p = sub.add_parser("discover", help="find public job boards for a list of companies")
    p.add_argument("candidates")
    p.add_argument("out")
    p.set_defaults(func=cmd_discover)
    p = sub.add_parser("bench-fetch", help="fetch the public benchmark corpus (.bench/)")
    p.add_argument("--registry", default=str(REPO_DIR / "sources" / "registry.yaml"))
    p.add_argument("--per-board", type=int, default=150)
    p.set_defaults(func=cmd_bench_fetch)
    p = sub.add_parser("bench-run", help="run the public benchmark on .bench/corpus.jsonl")
    p.add_argument("--split", choices=["test", "tune"], default="test")
    p.add_argument("--embedding-model", default="", help="fastembed model; empty = lexical only")
    p.add_argument("--runs", type=int, default=1000, help="bootstrap draws")
    p.add_argument("--fetched", default="", help="date the corpus was fetched, for the report")
    p.add_argument("--out", default=str(REPO_DIR / "docs" / "benchmarks" / "PUBLIC_RESULTS.md"))
    p.set_defaults(func=cmd_bench_run)
    p = sub.add_parser("ingest", help="fetch the sources that are due (incremental)")
    p.add_argument("--kind", choices=KINDS)
    p.add_argument("--all", action="store_true", help="ignore freshness and failure backoff")
    p.add_argument("--stale-hours", type=float, help="refetch sources older than this")
    p.add_argument("--json", action="store_true", help="JSON lines (structured logs)")
    p.set_defaults(func=cmd_ingest)
    p = sub.add_parser("embed", help="compute missing job embeddings (needs --extra semantic)")
    p.add_argument("--limit", type=int, default=5000)
    p.set_defaults(func=cmd_embed)
    sub.add_parser(
        "stats", help="aggregate usage figures (no personal data, small counts hidden)"
    ).set_defaults(func=cmd_stats)
    p = sub.add_parser("serve", help="run the API")
    p.add_argument("--host", default="127.0.0.1")
    # PORT: set by most hosting platforms (Render, Koyeb, Cloud Run...).
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    p.set_defaults(func=cmd_serve)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
