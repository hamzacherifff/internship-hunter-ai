"""Registry discovery: only boards that really answer with open jobs are kept."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from hunter_ai.ingestion.discover import probe, slug_candidates
from hunter_ai.ingestion.http import Fetcher


def test_slug_candidates() -> None:
    assert slug_candidates("Hudson River Trading") == [
        "hudsonrivertrading",
        "hudson-river-trading",
        "hudson_river_trading",
    ]
    assert slug_candidates("Stripe") == ["stripe"]
    assert slug_candidates("Checkout.com") == ["checkoutcom", "checkout-com", "checkout_com"]


def _run(handler: Any, slugs: list[str], kinds: tuple[str, ...]) -> list[Any]:
    async def main() -> list[Any]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fetcher = Fetcher(client, per_host=2, retries=0, sleep=lambda _s: asyncio.sleep(0))
            return await probe(fetcher, "Acme", slugs, kinds)

    return asyncio.run(main())


def test_probe_keeps_only_answering_boards() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "greenhouse" in url and "/boards/acme/" in url:
            jobs = [
                {"id": 1, "title": "Data Science Intern", "absolute_url": "https://x/1"},
                {"id": 2, "title": "Staff Engineer", "absolute_url": "https://x/2"},
            ]
            return httpx.Response(200, json={"jobs": jobs})
        if "lever" in url:
            return httpx.Response(200, json=[])  # empty list: not counted as a board
        if "smartrecruiters" in url:
            return httpx.Response(200, json={"content": []})  # unknown company
        return httpx.Response(404)

    boards = _run(handler, ["acme", "acme-inc"], ("greenhouse", "lever", "smartrecruiters"))
    assert [(b.kind, b.slug, b.jobs, b.internships) for b in boards] == [
        ("greenhouse", "acme", 2, 1)
    ]


def test_probe_picks_the_largest_alias_and_survives_bad_payloads() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.endswith("/acme"):
            return httpx.Response(
                200, json={"jobs": [{"title": "Intern", "jobUrl": "u", "id": "a"}]}
            )
        if url.endswith("/acmeinc"):
            two = [{"title": t, "jobUrl": "u", "id": t} for t in ("A", "B")]
            return httpx.Response(200, json={"jobs": two})
        if "lever" in url:
            return httpx.Response(200, json={"unexpected": "shape"})
        return httpx.Response(404)

    boards = _run(handler, ["acme", "acmeinc"], ("ashby", "lever"))
    assert [(b.kind, b.slug, b.jobs) for b in boards] == [("ashby", "acmeinc", 2)]


def test_review_flags_catch_namesakes_and_test_boards() -> None:
    from hunter_ai.ingestion.discover import Board, review_flags

    real = Board("Ramp", "ashby", "ramp", 173, 3, {"US": 150})
    stub = Board("Ramp", "greenhouse", "ramp", 1, 0, {}, "RAMP")
    assert review_flags(real, "US", [stub]) == []
    assert "another board" in review_flags(stub, "US", [real])[0]  # 1 job vs 173

    namesake = Board("Sweep", "ashby", "sweep", 7, 0, {"US": 7})
    assert review_flags(namesake, "FR", [])[0].startswith("no job in FR")

    other = Board("Bird", "greenhouse", "bird", 3, 0, {}, "Bird Rides Inc")
    assert review_flags(other, "NL", []) == []  # name contains the expected one: kept
    wrong = Board("Mercury", "greenhouse", "mercury", 5, 0, {}, "Mercury Insurance")
    assert review_flags(wrong, "US", []) == []
    assert review_flags(Board("Alan", "ashby", "alan", 5, 0, {}, "Acme"), "FR", [])
