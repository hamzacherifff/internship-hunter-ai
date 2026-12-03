"""Job sources: the official public job-board APIs of applicant tracking systems (ATS).

These endpoints are published by the vendors precisely so that career sites and programs can
list a company's open jobs (no login, no scraping of HTML, no anti-bot circumvention):
- Greenhouse Job Board API  https://boards-api.greenhouse.io/v1/boards/{slug}/jobs
- Lever Postings API        https://api.lever.co/v0/postings/{slug}
- Ashby Job Board API       https://api.ashbyhq.com/posting-api/job-board/{slug}
- Workable widget API       https://apply.workable.com/api/v1/widget/accounts/{slug}
- SmartRecruiters Posting API https://api.smartrecruiters.com/v1/companies/{slug}/postings

Each parser is a pure function (JSON in, `RawJob` list out): tested on recorded payloads,
without network.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from hunter_ai.ingestion.http import Fetcher
from hunter_ai.ingestion.normalize import country_code, html_to_text, parse_date


@dataclass(frozen=True)
class RawJob:
    kind: str  # source kind: greenhouse, lever...
    slug: str  # board identifier at that source
    external_id: str  # unique across all sources: "greenhouse:acme:123"
    company: str
    title: str
    location: str
    country: str | None
    url: str | None
    description: str
    posted_at: date | None


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def parse_greenhouse(slug: str, company: str, data: Any) -> list[RawJob]:
    out = []
    for job in data.get("jobs", []) or []:
        location = _str((job.get("location") or {}).get("name"))
        out.append(
            RawJob(
                kind="greenhouse",
                slug=slug,
                external_id=f"greenhouse:{slug}:{job['id']}",
                company=company,
                title=_str(job.get("title")),
                location=location,
                country=country_code(location),
                url=job.get("absolute_url"),
                description=html_to_text(_str(job.get("content")), unescape_first=True),
                posted_at=parse_date(job.get("first_published") or job.get("updated_at")),
            )
        )
    return out


def parse_lever(slug: str, company: str, data: Any) -> list[RawJob]:
    out = []
    for job in data if isinstance(data, list) else []:
        location = _str((job.get("categories") or {}).get("location"))
        parts = [_str(job.get("descriptionPlain"))]
        parts += [html_to_text(_str(s.get("content"))) for s in job.get("lists") or []]
        parts.append(_str(job.get("additionalPlain")))
        out.append(
            RawJob(
                kind="lever",
                slug=slug,
                external_id=f"lever:{slug}:{job['id']}",
                company=company,
                title=_str(job.get("text")),
                location=location,
                country=country_code(job.get("country")) or country_code(location),
                url=job.get("hostedUrl"),
                description="\n".join(p for p in parts if p),
                posted_at=parse_date(job.get("createdAt")),
            )
        )
    return out


def parse_ashby(slug: str, company: str, data: Any) -> list[RawJob]:
    out = []
    for job in data.get("jobs", []) or []:
        if job.get("isListed") is False:
            continue
        address = (job.get("address") or {}).get("postalAddress") or {}
        location = _str(job.get("location"))
        out.append(
            RawJob(
                kind="ashby",
                slug=slug,
                external_id=f"ashby:{slug}:{job['id']}",
                company=company,
                title=_str(job.get("title")),
                location=location,
                country=country_code(address.get("addressCountry")) or country_code(location),
                url=job.get("jobUrl"),
                description=_str(job.get("descriptionPlain"))
                or html_to_text(_str(job.get("descriptionHtml"))),
                posted_at=parse_date(job.get("publishedAt")),
            )
        )
    return out


def parse_workable(slug: str, company: str, data: Any) -> list[RawJob]:
    out = []
    for job in data.get("jobs", []) or []:
        city, country = _str(job.get("city")), _str(job.get("country"))
        locations = job.get("locations") or []
        code = locations[0].get("countryCode") if locations else None
        out.append(
            RawJob(
                kind="workable",
                slug=slug,
                external_id=f"workable:{slug}:{job.get('shortcode')}",
                company=company,
                title=_str(job.get("title")),
                location=", ".join(x for x in (city, country) if x),
                country=country_code(code) or country_code(country),
                url=job.get("url") or job.get("shortlink"),
                description=html_to_text(_str(job.get("description"))),
                posted_at=parse_date(job.get("published_on")),
            )
        )
    return out


SR_SECTIONS = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")


def parse_smartrecruiters_detail(slug: str, company: str, info: Any) -> RawJob:
    loc = info.get("location") or {}
    sections = (info.get("jobAd") or {}).get("sections") or {}
    text = "\n".join(
        html_to_text(_str((sections.get(key) or {}).get("text"))) for key in SR_SECTIONS
    )
    return RawJob(
        kind="smartrecruiters",
        slug=slug,
        external_id=f"smartrecruiters:{slug}:{info['id']}",
        company=company,
        title=_str(info.get("name")),
        location=_str(loc.get("fullLocation")),
        country=country_code(loc.get("country")),
        url=info.get("postingUrl"),
        description=text.strip(),
        posted_at=parse_date(info.get("releasedDate")),
    )


Parser = Callable[[str, str, Any], list[RawJob]]
LIST_URLS: dict[str, str] = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true",
}
PARSERS: dict[str, Parser] = {
    "greenhouse": parse_greenhouse,
    "lever": parse_lever,
    "ashby": parse_ashby,
    "workable": parse_workable,
}
KINDS = (*PARSERS, "smartrecruiters")
SMARTRECRUITERS_DETAILS = 40  # detail requests per board and run, at most
SMARTRECRUITERS_TERMS = ("intern", "stage", "trainee")  # server-side keyword search


async def fetch_source(
    fetcher: Fetcher, kind: str, slug: str, company: str, title_ok: Callable[[str], bool]
) -> list[RawJob]:
    """All internship-like postings of one board. Raises FetchError on failure."""
    if kind in PARSERS:
        data = await fetcher.json(LIST_URLS[kind].format(slug=slug))
        return [j for j in PARSERS[kind](slug, company, data) if title_ok(j.title)]
    if kind == "smartrecruiters":
        # The list has no descriptions: one detail request per internship (capped).
        base = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
        found: dict[str, None] = {}  # ordered set
        for term in SMARTRECRUITERS_TERMS:
            listing = await fetcher.json(f"{base}?limit=100&q={term}")
            for j in listing.get("content", []) or []:
                if title_ok(_str(j.get("name"))):
                    found[str(j["id"])] = None
        ids = list(found)[:SMARTRECRUITERS_DETAILS]
        return [
            parse_smartrecruiters_detail(slug, company, await fetcher.json(f"{base}/{i}"))
            for i in ids
        ]
    raise ValueError(f"unknown source kind: {kind}")
