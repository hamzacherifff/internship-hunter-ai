"""Registry discovery: find which public job-board API (if any) serves a company.

Given candidate slugs ("stripe", "hudson-river-trading"...), each supported ATS's public
listing endpoint is tried. A board is kept only if the vendor's API answers 200 with a
well-formed listing holding at least one job. Nothing is guessed or assumed.

An answering board is not proof of identity: slugs are first come, first served, and
"palantir" or "sweep" can belong to another company with the same name. So each board also
carries evidence, and `review_flags` lists what does not fit:

- `vendor_name`: the company name the vendor itself returns (Greenhouse, SmartRecruiters);
  a name that does not contain the expected one is flagged;
- `countries`: where the jobs are; a board whose jobs have known locations, none of them in
  the candidate's home country, is flagged;
- a board much smaller than another board found for the same company is flagged (often a
  test or abandoned account).

Flagged boards go to a review list, not to the registry imported by default.

Same politeness as ingestion: per-host concurrency limit, generic User-Agent, one request
per (company, slug, vendor) candidate, 404s never retried.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from hunter_ai.ingestion.http import Fetcher, FetchError
from hunter_ai.ingestion.normalize import country_code, looks_like_internship, normalize
from hunter_ai.ingestion.sources import LIST_URLS, PARSERS

PROBE_KINDS = ("greenhouse", "lever", "ashby", "workable")
SMARTRECRUITERS = "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
SMALL_BOARD_RATIO = 0.1  # a board under 10% of the company's largest board is suspicious


@dataclass(frozen=True)
class Board:
    company: str
    kind: str
    slug: str
    jobs: int
    internships: int
    countries: dict[str, int] = field(default_factory=dict)  # ISO-2 -> jobs located there
    vendor_name: str | None = None


def slug_candidates(name: str) -> list[str]:
    """'Hudson River Trading' -> hudsonrivertrading, hudson-river-trading, hudson_river_trading."""
    words = re.findall(r"[a-z0-9]+", name.lower())
    out = ["".join(words), "-".join(words), "_".join(words)]
    return list(dict.fromkeys(s for s in out if s))


@dataclass(frozen=True)
class Listing:
    titles: list[str]
    countries: list[str | None]
    vendor_name: str | None


def _single(names: set[str]) -> str | None:
    names.discard("")
    return next(iter(names)) if len(names) == 1 else None


def _listing(kind: str, slug: str, data: Any) -> Listing | None:
    """What a listing says, or None if the payload is not a real listing."""
    try:
        if kind == "smartrecruiters":
            content = data.get("content", [])
            return Listing(
                [str(j.get("name", "")) for j in content],
                [country_code((j.get("location") or {}).get("country")) for j in content],
                _single({str((j.get("company") or {}).get("name", "")) for j in content}),
            )
        jobs = PARSERS[kind](slug, "", data)
        vendor = None
        if kind == "greenhouse":
            vendor = _single({str(j.get("company_name") or "") for j in data.get("jobs", [])})
        return Listing([j.title for j in jobs], [j.country for j in jobs], vendor)
    except (AttributeError, KeyError, TypeError):
        return None


async def probe(
    fetcher: Fetcher, company: str, slugs: list[str], kinds: tuple[str, ...] = PROBE_KINDS
) -> list[Board]:
    async def one(kind: str, slug: str) -> Board | None:
        url = (
            SMARTRECRUITERS.format(slug=slug)
            if kind == "smartrecruiters"
            else LIST_URLS[kind].format(slug=slug)
        )
        url = url.replace("?content=true", "").replace("?details=true", "")
        try:
            data = await fetcher.json(url)
        except FetchError:
            return None
        listing = _listing(kind, slug, data)
        # Some vendors answer 200 with an empty list for unknown names: a board counts only
        # if it lists at least one open job.
        if listing is None or not listing.titles:
            return None
        return Board(
            company=company,
            kind=kind,
            slug=slug,
            jobs=len(listing.titles),
            internships=sum(looks_like_internship(t) for t in listing.titles),
            countries=dict(Counter(c for c in listing.countries if c)),
            vendor_name=listing.vendor_name,
        )

    results = await asyncio.gather(*(one(k, s) for k in kinds for s in slugs))
    # One board per vendor: the slug with the most jobs (aliases sometimes all answer).
    best: dict[str, Board] = {}
    for b in results:
        if b is not None and (b.kind not in best or b.jobs > best[b.kind].jobs):
            best[b.kind] = b
    return list(best.values())


def review_flags(board: Board, home: str, others: list[Board]) -> list[str]:
    """Reasons to doubt that this board belongs to the intended company (empty = none)."""
    flags = []
    if board.vendor_name:
        want = normalize(board.company).replace(" ", "")
        got = normalize(board.vendor_name).replace(" ", "")
        if want not in got and got not in want:
            flags.append(f"vendor name is {board.vendor_name!r}")
    if sum(board.countries.values()) and not board.countries.get(home.upper()):
        top = ", ".join(c for c, _ in Counter(board.countries).most_common(3))
        flags.append(f"no job in {home.upper()} (jobs in {top})")
    largest = max((o.jobs for o in others), default=0)
    if largest and board.jobs < SMALL_BOARD_RATIO * largest:
        flags.append(f"{board.jobs} jobs vs {largest} on another board found for the name")
    return flags
