"""Ingestion: parsers on recorded-shape payloads, polite HTTP client, upsert/dedup/expiry.

No network: httpx.MockTransport answers every request.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from hunter_ai.db.models import Company, Job, JobSource, Source
from hunter_ai.ingestion.http import Fetcher, FetchError, retry_after_seconds
from hunter_ai.ingestion.normalize import (
    canonical_key,
    company_key,
    country_code,
    html_to_text,
    looks_like_internship,
    normalize,
    parse_date,
)
from hunter_ai.ingestion.run import EMPTY_GUARD, ingest
from hunter_ai.ingestion.sources import (
    parse_ashby,
    parse_greenhouse,
    parse_lever,
    parse_smartrecruiters_detail,
    parse_workable,
)

# ------------------------------------------------------------------ normalisation


def test_html_to_text_strips_tags_and_scripts() -> None:
    raw = "&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;"
    assert html_to_text(raw, unescape_first=True) == "Hello & welcome"
    assert html_to_text("<ul><li>A</li><li>B</li></ul>") == "A\nB"


def test_identity_normalisation() -> None:
    assert normalize("Stagiaire Data (H/F) – Paris") == "stagiaire data paris"
    assert company_key("Acme Technologies Inc.") == "acme"
    a = canonical_key("Acme Inc", "Data Intern (M/F/D)", "Paris")
    assert a == canonical_key("ACME", "Data Intern", "paris")
    assert a != canonical_key("Acme", "Data Intern", "Lyon")


def test_country_and_title_and_dates() -> None:
    assert country_code("FR") == "FR"
    assert country_code("Paris, France") == "FR"
    assert country_code("London") == "GB"
    assert country_code("United States") == "US"
    assert country_code("Atlantis") is None
    assert country_code(None) is None
    assert looks_like_internship("Data Science Intern")
    assert looks_like_internship("Stage - Analyste")
    assert not looks_like_internship("Senior Internal Auditor")
    assert parse_date("2026-11-02T10:00:00Z") == date(2026, 11, 2)
    assert parse_date(1_700_000_000_000) is not None
    assert parse_date("not a date") is None


# ------------------------------------------------------------------ parsers


def test_parse_greenhouse() -> None:
    data = {
        "jobs": [
            {
                "id": 1,
                "title": "Data Intern",
                "location": {"name": "Paris, France"},
                "absolute_url": "https://example.com/1",
                "content": "&lt;p&gt;Python&lt;/p&gt;",
                "first_published": "2026-10-01T00:00:00Z",
            }
        ]
    }
    (j,) = parse_greenhouse("acme", "Acme", data)
    assert j.external_id == "greenhouse:acme:1"
    assert j.country == "FR" and j.description == "Python"
    assert j.posted_at == date(2026, 10, 1)


def test_parse_lever_ashby_workable_smartrecruiters() -> None:
    (lv,) = parse_lever(
        "acme",
        "Acme",
        [
            {
                "id": "x",
                "text": "ML Intern",
                "categories": {"location": "London"},
                "country": "GB",
                "descriptionPlain": "Intro",
                "lists": [{"content": "<li>PyTorch</li>"}],
                "additionalPlain": "Benefits",
                "hostedUrl": "https://example.com/x",
                "createdAt": 1_700_000_000_000,
            }
        ],
    )
    assert lv.country == "GB" and lv.description == "Intro\nPyTorch\nBenefits"
    ash = parse_ashby(
        "acme",
        "Acme",
        {
            "jobs": [
                {"id": "a", "title": "Intern", "isListed": True, "location": "Berlin"},
                {"id": "b", "title": "Hidden", "isListed": False},
            ]
        },
    )
    assert [j.title for j in ash] == ["Intern"] and ash[0].country == "DE"
    (wk,) = parse_workable(
        "acme",
        "Acme",
        {
            "jobs": [
                {
                    "shortcode": "S1",
                    "title": "Intern",
                    "city": "Madrid",
                    "country": "Spain",
                    "locations": [{"countryCode": "ES"}],
                    "description": "<p>SQL</p>",
                }
            ]
        },
    )
    assert wk.location == "Madrid, Spain" and wk.country == "ES" and wk.description == "SQL"
    sr = parse_smartrecruiters_detail(
        "acme",
        "Acme",
        {
            "id": "9",
            "name": "Intern",
            "location": {"fullLocation": "Paris, France", "country": "fr"},
            "jobAd": {"sections": {"jobDescription": {"text": "<p>Excel</p>"}}},
        },
    )
    assert sr.country == "FR" and sr.description == "Excel"


# ------------------------------------------------------------------ HTTP client


def make_fetcher(handler: Callable[[httpx.Request], httpx.Response]) -> tuple[Fetcher, list[float]]:
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Fetcher(client, retries=3, base_delay_s=0.01, sleep=fake_sleep), sleeps


def test_retry_after_header_forms() -> None:
    assert retry_after_seconds("5") == 5.0
    assert retry_after_seconds("99999") == 120.0  # capped
    now = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    assert retry_after_seconds("Thu, 01 Jan 2026 12:00:30 GMT", now) == 30.0
    assert retry_after_seconds("garbage") is None
    assert retry_after_seconds(None) is None


def test_fetcher_retries_429_honouring_retry_after_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json={"ok": True})

    fetcher, sleeps = make_fetcher(handler)
    assert asyncio.run(fetcher.json("https://api.example.com/x")) == {"ok": True}
    assert sleeps == [7.0, 7.0]


def test_fetcher_does_not_retry_404_and_gives_up_after_retries() -> None:
    fetcher, sleeps = make_fetcher(lambda _r: httpx.Response(404))
    with pytest.raises(FetchError) as e:
        asyncio.run(fetcher.json("https://api.example.com/x"))
    assert e.value.status == 404 and sleeps == []

    def boom(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow")

    fetcher, sleeps = make_fetcher(boom)
    with pytest.raises(FetchError):
        asyncio.run(fetcher.json("https://api.example.com/x"))
    assert len(sleeps) == 3 and fetcher.requests == 4


def test_fetcher_limits_concurrency_per_host() -> None:
    active = {"now": 0, "max": 0}

    async def handler(_req: httpx.Request) -> httpx.Response:
        active["now"] += 1
        active["max"] = max(active["max"], active["now"])
        await asyncio.sleep(0.01)
        active["now"] -= 1
        return httpx.Response(200, json={})

    async def main() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        fetcher = Fetcher(client, per_host=2)
        await asyncio.gather(*(fetcher.json("https://h.example.com/") for _ in range(8)))

    asyncio.run(main())
    assert active["max"] == 2


# ------------------------------------------------------------------ end-to-end ingestion


def gh_job(i: int, title: str, location: str = "Paris, France", content: str = "Text") -> Any:
    return {"id": i, "title": title, "location": {"name": location}, "content": content}


class Boards:
    """Mutable fake API: tests change the payloads between runs."""

    def __init__(self) -> None:
        self.greenhouse: dict[str, Any] = {}
        self.lever: dict[str, Any] = {}
        self.fail: set[str] = set()

    def handler(self, req: httpx.Request) -> httpx.Response:
        slug = req.url.path.rstrip("/").split("/")[-1]
        if req.url.host == "boards-api.greenhouse.io":
            slug = req.url.path.split("/")[3]
            if slug in self.fail:
                return httpx.Response(503)
            return httpx.Response(200, json={"jobs": self.greenhouse.get(slug, [])})
        if req.url.host == "api.lever.co":
            return httpx.Response(200, json=self.lever.get(slug, []))
        return httpx.Response(404)


def run(db: Session, boards: Boards) -> Any:
    async def main() -> Any:
        client = httpx.AsyncClient(transport=httpx.MockTransport(boards.handler))

        async def no_sleep(_s: float) -> None:
            return None

        fetcher = Fetcher(client, retries=1, sleep=no_sleep)
        return await ingest(db, fetcher, db.scalars(select(Source)).all())

    return asyncio.run(main())


@pytest.fixture
def boards(db: Session) -> Boards:
    acme = Company(key="acme", name="Acme")
    db.add(acme)
    db.flush()
    db.add_all(
        [
            Source(kind="greenhouse", slug="acme", company_id=acme.id),
            Source(kind="lever", slug="acme", company_id=acme.id),
        ]
    )
    db.commit()
    return Boards()


def test_ingest_filters_titles_and_dedups_across_sources(db: Session, boards: Boards) -> None:
    boards.greenhouse["acme"] = [gh_job(1, "Data Intern"), gh_job(2, "Senior Engineer")]
    boards.lever["acme"] = [
        {"id": "L1", "text": "Data Intern", "categories": {"location": "Paris, France"}}
    ]
    rep = run(db, boards)
    totals = rep.totals()
    assert totals["new"] == 1 and totals["merged"] == 1 and totals["failed_sources"] == 0
    jobs = db.scalars(select(Job)).all()
    assert [j.title for j in jobs] == ["Data Intern"]
    assert len(jobs[0].sources) == 2
    assert jobs[0].description == "Text"  # the first source's text is kept


def test_ingest_updates_changed_text_and_resets_embedding(db: Session, boards: Boards) -> None:
    boards.greenhouse["acme"] = [gh_job(1, "Data Intern", content="v1")]
    run(db, boards)
    job = db.scalars(select(Job)).one()
    job.embedding = [0.1] * 384
    db.commit()
    boards.greenhouse["acme"] = [gh_job(1, "Data Intern", content="v2")]
    rep = run(db, boards)
    db.refresh(job)
    assert rep.totals()["updated"] == 1
    assert job.description == "v2" and job.embedding is None


def test_ingest_expires_only_after_a_successful_listing(db: Session, boards: Boards) -> None:
    boards.greenhouse["acme"] = [gh_job(1, "Data Intern"), gh_job(2, "ML Intern")]
    run(db, boards)
    # The board fails: nothing may expire.
    boards.fail.add("acme")
    rep = run(db, boards)
    gh = next(s for s in rep.sources if s.kind == "greenhouse")
    assert not gh.ok and "503" in gh.error
    assert all(j.expired_at is None for j in db.scalars(select(Job)))
    src = db.scalars(select(Source).where(Source.kind == "greenhouse")).one()
    assert src.consecutive_failures == 1 and src.last_status == "error"
    # The board answers again without posting 2: posting 2 expires, posting 1 stays.
    boards.fail.clear()
    boards.greenhouse["acme"] = [gh_job(1, "Data Intern")]
    rep = run(db, boards)
    assert rep.totals()["expired"] == 1
    expired = {j.title: j.expired_at is not None for j in db.scalars(select(Job))}
    assert expired == {"Data Intern": False, "ML Intern": True}
    db.refresh(src)
    assert src.consecutive_failures == 0
    # It comes back: it is active again.
    boards.greenhouse["acme"] = [gh_job(1, "Data Intern"), gh_job(2, "ML Intern")]
    run(db, boards)
    assert all(j.expired_at is None for j in db.scalars(select(Job)))
    assert db.scalar(select(JobSource).where(JobSource.external_id == "greenhouse:acme:2"))


def test_sudden_empty_listing_expires_nothing(db: Session, boards: Boards) -> None:
    boards.greenhouse["acme"] = [gh_job(i, f"Intern {i}") for i in range(EMPTY_GUARD)]
    run(db, boards)
    boards.greenhouse["acme"] = []
    rep = run(db, boards)
    gh = next(s for s in rep.sources if s.kind == "greenhouse")
    assert gh.ok and "nothing expired" in gh.error
    assert all(j.expired_at is None for j in db.scalars(select(Job)))


# ------------------------------------------------------------------ incremental runs, rate


def test_is_due_freshness_and_failure_backoff() -> None:
    from datetime import timedelta

    from hunter_ai.ingestion.run import is_due

    at = datetime(2026, 12, 1, 12, tzinfo=UTC)
    stale = timedelta(hours=6)
    src = Source(kind="greenhouse", slug="x", enabled=True, consecutive_failures=0)
    assert is_due(src, at, stale)  # never fetched
    src.last_run_at = src.last_ok_at = at - timedelta(hours=1)
    assert not is_due(src, at, stale)  # fresh
    assert is_due(src, at, timedelta(0))  # stale_after 0 = always
    src.last_ok_at = src.last_run_at = at - timedelta(hours=7)
    assert is_due(src, at, stale)
    # Failing: 1 h, 2 h, 4 h... capped at 24 h after the last attempt.
    src.consecutive_failures, src.last_run_at = 3, at - timedelta(hours=3)
    assert not is_due(src, at, stale)
    src.last_run_at = at - timedelta(hours=4)
    assert is_due(src, at, stale)
    src.consecutive_failures, src.last_run_at = 30, at - timedelta(hours=24)
    assert is_due(src, at, stale)
    src.enabled = False
    assert not is_due(src, at, stale)


def test_fetcher_spaces_requests_to_the_same_host() -> None:
    waits: list[float] = []

    async def fake_sleep(s: float) -> None:
        waits.append(round(s, 3))

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    async def main() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            f = Fetcher(
                client, per_host=4, sleep=fake_sleep, min_interval_s=0.5, clock=lambda: 100.0
            )
            await asyncio.gather(*(f.json(f"https://a.test/{i}") for i in range(3)))
            await f.json("https://b.test/x")  # another host: its own schedule

    asyncio.run(main())
    # Frozen clock: the 3 requests to a.test get slots 0, 0.5 and 1.0 s; b.test waits 0.
    assert sorted(waits) == [0.5, 1.0]


def test_safe_url_keeps_only_http_links() -> None:
    from hunter_ai.ingestion.normalize import safe_url

    assert safe_url(" https://jobs.example.com/1 ") == "https://jobs.example.com/1"
    assert safe_url("javascript:alert(1)") is None
    assert safe_url("JavaScript:alert(1)") is None
    assert safe_url("data:text/html,x") is None
    assert safe_url(None) is None and safe_url("") is None
