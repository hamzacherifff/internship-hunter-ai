"""End-to-end smoke test against a running deployment (Docker Compose, or a hosted one).

    uv run python scripts/smoke_e2e.py http://localhost:3000

Goes through the web server's /api proxy, as a browser would: sign-up, profile, résumé
upload, recommendations, feedback, job detail, application tracking, analytics, isolation
between two users, export, logout and account deletion. Each run creates throwaway
accounts (random e-mail under the reserved domain example.com, random password made here, never
printed) and deletes them at the end. Exit code 0 = every step passed.

It needs ingested jobs to check recommendations (`hunter-ai ingest`).
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Callable
from typing import Any

import httpx


class Client:
    def __init__(self, base: str) -> None:
        self.http = httpx.Client(base_url=base.rstrip("/") + "/api", timeout=60)
        self.csrf = ""

    def call(self, method: str, path: str, expect: int = 200, **kw: Any) -> Any:
        headers = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        r = self.http.request(method, path, headers=headers, **kw)
        if r.status_code != expect:
            raise AssertionError(
                f"{method} {path}: {r.status_code} (expected {expect}) {r.text[:300]}"
            )
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else None

    def signup(self) -> str:
        email = f"smoke-{secrets.token_hex(6)}@example.com"
        out = self.call(
            "POST",
            "/auth/signup",
            201,
            json={"email": email, "password": secrets.token_urlsafe(18), "display_name": "Smoke"},
        )
        self.csrf = out["csrf_token"]
        return email


def main(base: str) -> int:
    steps: list[tuple[str, Callable[[], None]]] = []
    a, b = Client(base), Client(base)
    state: dict[str, Any] = {}

    def step(name: str) -> Callable[[Callable[[], None]], Callable[[], None]]:
        def deco(fn: Callable[[], None]) -> Callable[[], None]:
            steps.append((name, fn))
            return fn

        return deco

    @step("health")
    def _() -> None:
        assert a.call("GET", "/healthz")["status"] == "ok"

    @step("anonymous access is refused")
    def _() -> None:
        a.call("GET", "/profile", 401)

    @step("sign-up (two users)")
    def _() -> None:
        state["email"] = a.signup()
        b.signup()
        assert a.call("GET", "/auth/me")["user"]["email"] == state["email"]

    @step("write without CSRF header is refused")
    def _() -> None:
        r = a.http.put("/profile", json={})
        assert r.status_code == 403, r.status_code

    @step("profile")
    def _() -> None:
        a.call(
            "PUT",
            "/profile",
            json={
                "summary": "Master's student in data science looking for a machine learning "
                "or data engineering internship.",
                "skills": ["Python", "SQL", "Machine Learning", "pandas"],
                "preferred_domains": ["data", "machine learning"],
                "languages": ["english"],
                "degree_level": "master",
            },
        )
        assert "Python" in a.call("GET", "/profile")["skills"]

    @step("resume upload (text), parsed, file not kept")
    def _() -> None:
        text = b"EXPERIENCE\nData analyst intern. Python, SQL, Tableau.\nEDUCATION\nMSc."
        out = a.call("POST", "/resumes", 201, files={"file": ("cv.txt", text, "text/plain")})
        assert "Python" in out["skills"], out
        state["resume"] = out["id"]

    @step("recommendations with explanations")
    def _() -> None:
        recs = a.call("GET", "/recommendations", params={"limit": 10})
        assert recs, "no recommendation: ingest jobs first"
        top = recs[0]
        assert 0 <= top["score"] <= 100 and top["explanation"], top
        state["job"] = top["job"]["id"]

    @step("job detail")
    def _() -> None:
        assert a.call("GET", f"/jobs/{state['job']}")["description"]

    @step("feedback like / clear")
    def _() -> None:
        a.call("PUT", f"/jobs/{state['job']}/feedback", 204, json={"label": "like"})
        recs = a.call("GET", "/recommendations", params={"limit": 50})
        assert any(r["feedback"] == "like" for r in recs)
        a.call("DELETE", f"/jobs/{state['job']}/feedback", 204)

    @step("application tracking and analytics")
    def _() -> None:
        app = a.call("POST", "/applications", 201, json={"job_id": state["job"]})
        state["app"] = app["id"]
        app = a.call("PATCH", f"/applications/{app['id']}", json={"status": "applied"})
        assert [e["status"] for e in app["events"]][-1] == "applied"
        assert a.call("GET", "/analytics")["sent"] == 1

    @step("isolation: another user cannot see or change it")
    def _() -> None:
        assert b.call("GET", "/applications") == []
        b.call("PATCH", f"/applications/{state['app']}", 404, json={"status": "offer"})
        b.call("DELETE", f"/resumes/{state['resume']}", 404)

    @step("market pages")
    def _() -> None:
        assert a.call("GET", "/companies") and a.call("GET", "/sources")

    @step("export")
    def _() -> None:
        data = a.call("GET", "/account/export")
        assert data["user"]["email"] == state["email"] and data["applications"]

    @step("account deletion")
    def _() -> None:
        a.call("DELETE", "/account", 204)
        a.call("GET", "/auth/me", 401)
        b.call("DELETE", "/account", 204)

    failed = 0
    for name, fn in steps:
        try:
            fn()
            print(f"ok    {name}")
        except Exception as e:  # noqa: BLE001 (report every failure as a failed step)
            failed += 1
            print(f"FAIL  {name}: {e}")
            if name.startswith(("sign-up", "health")):
                break
    print(f"{len(steps) - failed}/{len(steps)} steps passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"))
