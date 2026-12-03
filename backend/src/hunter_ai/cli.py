"""Command line: `hunter-ai migrate | import-sources FILE | ingest | embed | serve`."""

from __future__ import annotations

import argparse
import asyncio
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


def cmd_ingest(args: argparse.Namespace) -> None:
    settings = get_settings()

    async def main() -> None:
        async with make_client(settings.user_agent, settings.ingest_timeout_s) as client:
            fetcher = Fetcher(client, per_host=settings.ingest_per_host)
            with Session(get_engine()) as db:
                query = select(Source)
                if args.kind:
                    query = query.where(Source.kind == args.kind)
                report = await ingest(db, fetcher, db.scalars(query).all())
        for s in report.sources:
            state = "ok " if s.ok else "ERR"
            print(
                f"{state} {s.kind:16} {s.slug:24} found={s.found:<4} new={s.new:<4} "
                f"merged={s.merged:<3} updated={s.updated:<3} expired={s.expired:<3} "
                f"{s.seconds:.1f}s {s.error}"
            )
        print(f"totals: {report.totals()} | {report.requests} requests in {report.seconds:.1f}s")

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


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run(
        "hunter_ai.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        proxy_headers=True,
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
    p = sub.add_parser("ingest", help="fetch all enabled sources once")
    p.add_argument("--kind", choices=KINDS)
    p.set_defaults(func=cmd_ingest)
    p = sub.add_parser("embed", help="compute missing job embeddings (needs --extra semantic)")
    p.add_argument("--limit", type=int, default=5000)
    p.set_defaults(func=cmd_embed)
    p = sub.add_parser("serve", help="run the API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
