"""Polite asynchronous HTTP client for public job APIs.

- At most `per_host` concurrent requests per host (many companies share one ATS host:
  without this limit, 200 Greenhouse boards would mean 200 simultaneous requests).
- Retries on transient failures (timeouts, connection errors, 429, 5xx) with exponential
  backoff and jitter; a server's `Retry-After` header is honoured (capped).
- Never retries 4xx other than 429: a 404 means the board no longer exists.
- Generic User-Agent, no cookies, no personal data in requests.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_S = 120.0


class FetchError(Exception):
    def __init__(self, url: str, reason: str, status: int | None = None) -> None:
        super().__init__(f"{reason} ({url})")
        self.url = url
        self.reason = reason
        self.status = status


def retry_after_seconds(value: str | None, now: datetime | None = None) -> float | None:
    """`Retry-After` is either a number of seconds or an HTTP date."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return min(float(value), MAX_RETRY_AFTER_S)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    delta = (when - (now or datetime.now(UTC))).total_seconds()
    return min(max(delta, 0.0), MAX_RETRY_AFTER_S)


class Fetcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        per_host: int = 2,
        retries: int = 3,
        base_delay_s: float = 1.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        min_interval_s: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client
        self.per_host = per_host
        self.retries = retries
        self.base_delay_s = base_delay_s
        self.sleep = sleep  # injectable: tests run instantly
        # Rate limit per host: at most one request start every `min_interval_s` seconds,
        # on top of the concurrency limit (`per_host` requests in flight).
        self.min_interval_s = min_interval_s
        self.clock = clock
        self._next_start: dict[str, float] = {}
        self._limits: dict[str, asyncio.Semaphore] = {}
        self.requests = 0  # counted for the ingestion report

    def _limit(self, url: str) -> asyncio.Semaphore:
        host = urlsplit(url).netloc
        if host not in self._limits:
            self._limits[host] = asyncio.Semaphore(self.per_host)
        return self._limits[host]

    def _reserve(self, url: str) -> float:
        """Book the next start slot for this host; returns how long to wait for it.
        No await between reading and writing the slot, so concurrent tasks cannot
        book the same one."""
        host = urlsplit(url).netloc
        now = self.clock()
        start = max(now, self._next_start.get(host, now))
        self._next_start[host] = start + self.min_interval_s
        return start - now

    def _backoff(self, attempt: int) -> float:
        jitter = random.uniform(0, self.base_delay_s)  # noqa: S311 (not cryptographic)
        return float(self.base_delay_s * 2**attempt + jitter)

    async def json(self, url: str, body: dict[str, Any] | None = None) -> Any:
        """GET (or POST when `body` is given) and decode JSON, with retries."""
        last: FetchError | None = None
        for attempt in range(self.retries + 1):
            delay: float | None = None
            try:
                async with self._limit(url):
                    if self.min_interval_s and (wait := self._reserve(url)) > 0:
                        await self.sleep(wait)
                    self.requests += 1
                    if body is None:
                        resp = await self.client.get(url)
                    else:
                        resp = await self.client.post(url, json=body)
                if resp.status_code < 400:
                    try:
                        return resp.json()
                    except ValueError as e:
                        raise FetchError(url, "invalid JSON", resp.status_code) from e
                last = FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
                if resp.status_code not in RETRY_STATUS:
                    raise last
                delay = retry_after_seconds(resp.headers.get("Retry-After"))
            except httpx.TransportError as e:  # timeouts, DNS, refused connections
                last = FetchError(url, type(e).__name__)
            if attempt < self.retries:
                await self.sleep(delay if delay is not None else self._backoff(attempt))
        assert last is not None  # noqa: S101 (the loop ran at least once)
        raise last


def make_client(user_agent: str, timeout_s: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": user_agent, "Accept": "application/json"},
        timeout=timeout_s,
        follow_redirects=True,
    )
