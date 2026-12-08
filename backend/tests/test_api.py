"""API: auth, CSRF, per-user isolation, recommendations, applications, analytics, resumes.

Each test gets its own SQLite database; the job market is seeded with synthetic postings.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from hunter_ai.api import deps
from hunter_ai.api.app import create_app
from hunter_ai.cli import import_sources
from hunter_ai.db.models import Company, Job, Source
from hunter_ai.db.session import get_db
from hunter_ai.ingestion.normalize import canonical_key

PASSWORD = "a-long-test-password"


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    deps.login_limiter.hits.clear()
    deps.signup_limiter.hits.clear()
    app = create_app()

    def override() -> Iterator[Session]:
        yield db

    app.dependency_overrides[get_db] = override
    acme = Company(key="acme", name="Acme", is_startup=True, batch="W26")
    db.add(acme)
    db.flush()
    for i, (title, text, country) in enumerate(
        [
            ("Data Science Intern", "6-month internship. Python, SQL, forecasting.", "FR"),
            ("Sales Intern", "Cold calls and CRM. 6-month internship.", "FR"),
            ("ML Intern", "Our 10-week internship program. Python, PyTorch.", "US"),
        ]
    ):
        db.add(
            Job(
                canonical_key=canonical_key("Acme", title, str(i)),
                company_id=acme.id,
                company_name="Acme",
                title=title,
                description=text,
                country=country,
            )
        )
    db.add(Source(kind="greenhouse", slug="acme", company_id=acme.id))
    db.commit()
    with TestClient(app) as c:
        yield c


def signup(c: TestClient, email: str = "ada@example.com") -> str:
    r = c.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    return str(r.json()["csrf_token"])


def test_health_and_security_headers(client: TestClient) -> None:
    r = client.get("/api/healthz")
    assert r.json() == {"status": "ok", "active_jobs": 3}
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]


def test_signup_login_logout_cycle(client: TestClient) -> None:
    csrf = signup(client)
    cookie = client.cookies.get("hunter_session")
    assert cookie and len(cookie) > 30
    assert client.get("/api/auth/me").json()["user"]["email"] == "ada@example.com"
    # Duplicate account and short password are refused.
    assert (
        client.post(
            "/api/auth/signup", json={"email": "ADA@example.com", "password": PASSWORD}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/auth/signup", json={"email": "b@example.com", "password": "short"}
        ).status_code
        == 422
    )
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    bad = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "x" * 12})
    assert bad.status_code == 401
    unknown = client.post("/api/auth/login", json={"email": "no@example.com", "password": PASSWORD})
    assert unknown.status_code == 401 and unknown.json() == bad.json()  # same message
    ok = client.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert ok.status_code == 200


def test_login_is_rate_limited(client: TestClient) -> None:
    signup(client)
    body = {"email": "ada@example.com", "password": "wrong-password-1"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_state_changes_require_csrf_token(client: TestClient) -> None:
    csrf = signup(client)
    body = {"summary": "Data student", "skills": ["Python"]}
    assert client.put("/api/profile", json=body).status_code == 403
    assert (
        client.put("/api/profile", json=body, headers={"X-CSRF-Token": "forged"}).status_code == 403
    )
    assert client.put("/api/profile", json=body, headers={"X-CSRF-Token": csrf}).status_code == 200


def test_profile_validation(client: TestClient) -> None:
    h = {"X-CSRF-Token": signup(client)}
    bad = client.put("/api/profile", json={"duration_min": 6, "duration_max": 4}, headers=h)
    assert bad.status_code == 422
    assert (
        client.put("/api/profile", json={"target_countries": ["France"]}, headers=h).status_code
        == 422
    )
    r = client.put(
        "/api/profile",
        json={"skills": [" Python ", "Python", ""], "target_countries": ["fr"]},
        headers=h,
    )
    assert r.json()["skills"] == ["Python"] and r.json()["target_countries"] == ["FR"]


def test_recommendations_feedback_and_isolation(client: TestClient) -> None:
    h = {"X-CSRF-Token": signup(client)}
    client.put(
        "/api/profile",
        json={
            "summary": "Data science student: forecasting.",
            "skills": ["Python", "SQL"],
            "preferred_domains": ["data science"],
            "avoided_domains": ["sales"],
            "earliest_start": str(date(2027, 3, 1)),
            "latest_start": str(date(2027, 4, 30)),
            "languages": ["english"],
        },
        headers=h,
    )
    recs = client.get("/api/recommendations").json()
    titles = [r["job"]["title"] for r in recs]
    assert titles[0] == "Data Science Intern"
    ml = next(r for r in recs if r["job"]["title"] == "ML Intern")
    assert any(c["name"] == "duration" and c["verdict"] == "issue" for c in ml["checks"])
    assert recs[0]["explanation"]
    # Hide one job: it disappears from this user's list only.
    sales = next(r for r in recs if r["job"]["title"] == "Sales Intern")["job"]["id"]
    assert (
        client.put(f"/api/jobs/{sales}/feedback", json={"label": "hide"}, headers=h).status_code
        == 204
    )
    assert sales not in [r["job"]["id"] for r in client.get("/api/recommendations").json()]
    assert client.get("/api/recommendations?country=us").json()[0]["job"]["title"] == "ML Intern"
    # Another user still sees it, and sees none of the first user's data.
    client.cookies.clear()
    signup(client, "bob@example.com")
    assert sales in [r["job"]["id"] for r in client.get("/api/recommendations").json()]
    assert client.get("/api/analytics").json()["feedback"] == {"like": 0, "dislike": 0, "hide": 0}


def test_applications_and_analytics(client: TestClient) -> None:
    h = {"X-CSRF-Token": signup(client)}
    job_id = client.get("/api/jobs").json()["items"][0]["id"]
    a = client.post("/api/applications", json={"job_id": job_id, "status": "applied"}, headers=h)
    assert a.status_code == 201 and a.json()["company"] == "Acme"
    app_id = a.json()["id"]
    client.post(
        "/api/applications",
        json={"company": "Beta", "title": "Intern", "status": "applied"},
        headers=h,
    )
    r = client.patch(f"/api/applications/{app_id}", json={"status": "interview"}, headers=h)
    assert [e["status"] for e in r.json()["events"]] == ["applied", "interview"]
    stats = client.get("/api/analytics").json()
    assert stats["sent"] == 2 and stats["response_rate"] == 0.5 and stats["positive_rate"] == 0.5
    assert stats["median_days_to_response"] is not None
    assert (
        client.post(
            "/api/applications",
            json={"company": "X", "title": "Y", "url": "javascript:alert(1)"},
            headers=h,
        ).status_code
        == 422
    )
    # Another user cannot read, change or delete it.
    client.cookies.clear()
    h2 = {"X-CSRF-Token": signup(client, "eve@example.com")}
    assert client.get("/api/applications").json() == []
    assert (
        client.patch(
            f"/api/applications/{app_id}", json={"status": "offer"}, headers=h2
        ).status_code
        == 404
    )
    assert client.delete(f"/api/applications/{app_id}", headers=h2).status_code == 404
    assert client.get("/api/analytics").json()["response_rate"] is None  # nothing sent: no 0%


def _pdf_bytes() -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_resume_upload_text_pdf_and_rejections(client: TestClient) -> None:
    h = {"X-CSRF-Token": signup(client)}
    cv = b"Ada Lovelace\nSkills\nPython, SQL, scikit-learn\nLanguages\nEnglish, French\n"
    r = client.post("/api/resumes", files={"file": ("cv.txt", cv, "text/plain")}, headers=h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["skills"] == ["Python", "SQL", "scikit-learn"]
    assert body["languages"] == ["english", "french"]
    assert "skills" in body["sections"]
    blank = client.post(
        "/api/resumes", files={"file": ("cv.pdf", _pdf_bytes(), "application/pdf")}, headers=h
    )
    assert blank.status_code == 201 and "scanned" in blank.json()["warnings"][0]
    fake = client.post(
        "/api/resumes", files={"file": ("cv.pdf", b"MZ\x90\x00", "application/pdf")}, headers=h
    )
    assert fake.status_code == 422
    exe = client.post(
        "/api/resumes", files={"file": ("cv.exe", b"x", "application/octet-stream")}, headers=h
    )
    assert exe.status_code == 422
    big = client.post(
        "/api/resumes",
        files={"file": ("cv.txt", b"a" * (6 * 1024 * 1024), "text/plain")},
        headers=h,
    )
    assert big.status_code == 413
    assert len(client.get("/api/resumes").json()) == 2


def test_export_and_delete_account(client: TestClient) -> None:
    h = {"X-CSRF-Token": signup(client)}
    client.post("/api/resumes", files={"file": ("cv.txt", b"Python", "text/plain")}, headers=h)
    client.post("/api/applications", json={"company": "Beta", "title": "Intern"}, headers=h)
    data = client.get("/api/account/export").json()
    assert data["user"]["email"] == "ada@example.com"
    assert len(data["resumes"]) == 1 and len(data["applications"]) == 1
    assert client.delete("/api/account", headers=h).status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    ok = client.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert ok.status_code == 401


def test_companies_and_sources(client: TestClient) -> None:
    signup(client)
    (acme,) = client.get("/api/companies?startups_only=true").json()
    assert acme["name"] == "Acme" and acme["open_internships"] == 3
    assert client.get("/api/sources").json()[0]["last_status"] == "never"
    assert client.get("/api/jobs?q=sales").json()["total"] == 1


def test_import_sources_file_then_companies_endpoint(
    client: TestClient, db: Session, tmp_path: Path
) -> None:
    f = tmp_path / "sources.yaml"
    f.write_text(
        "- {company: Beta Labs, kind: lever, slug: beta}\n"
        "- {company: Gamma, kind: ashby, slug: gamma, startup: true, industries: [ai]}\n",
        encoding="utf-8",
    )
    assert import_sources(db, f) == (2, 2)
    assert import_sources(db, f) == (2, 0)  # idempotent
    signup(client)
    names = {c["name"]: c for c in client.get("/api/companies").json()}
    assert names["Beta Labs"]["industries"] == [] and names["Gamma"]["industries"] == ["ai"]


def test_serve_trusts_forwarded_headers_only_from_configured_proxies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Regression: behind the bundled Next.js proxy, X-Forwarded-For comes unchanged from
    # the client. Trusting it by default would let anyone choose their address and dodge
    # the rate limits. Only loopback is trusted unless configured otherwise.
    import uvicorn

    from hunter_ai import cli

    seen: dict[str, object] = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: seen.update(kw))
    cli.main(["serve"])
    assert seen["proxy_headers"] is True
    assert seen["forwarded_allow_ips"] == "127.0.0.1,::1"


def test_database_url_gets_the_psycopg_driver() -> None:
    from hunter_ai.core.settings import Settings

    for given in ("postgres://u:p@h/db?sslmode=require", "postgresql://u:p@h/db?sslmode=require"):
        assert Settings(database_url=given).database_url == (
            "postgresql+psycopg://u:p@h/db?sslmode=require"
        )
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


# ------------------------------------------------------------------ e-mail flows


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[EmailMessage]]:
    """E-mail switched on with a fake SMTP: messages land in this list."""
    from hunter_ai.core import mailer
    from hunter_ai.core.settings import get_settings

    monkeypatch.setenv("HUNTER_SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("HUNTER_MAIL_FROM", "Internship Hunter <no-reply@example.org>")
    monkeypatch.setenv("HUNTER_PUBLIC_URL", "https://app.example.org/")
    get_settings.cache_clear()
    sent: list[EmailMessage] = []
    monkeypatch.setattr(mailer, "deliver", lambda msg, settings=None: sent.append(msg))
    deps.mail_limiter.hits.clear()
    yield sent
    get_settings.cache_clear()


def _link_token(msg: EmailMessage, path: str) -> str:
    body = msg.get_body(preferencelist=("plain",))
    assert body is not None
    match = re.search(rf"https://app\.example\.org/{path}\?token=(\S+)", body.get_content())
    assert match, body.get_content()
    return match.group(1)


def test_without_smtp_no_mail_routes_and_signup_still_works(client: TestClient) -> None:
    assert client.get("/api/config").json() == {"email": False, "signup": True}
    assert client.get("/api/ping").json() == {"status": "ok"}
    signup(client)
    assert client.get("/api/auth/me").json()["user"]["email_verified_at"] is None
    r = client.post("/api/auth/password/forgot", json={"email": "ada@example.com"})
    assert r.status_code == 404


def test_signup_sends_a_confirmation_link_that_works_once(
    client: TestClient, outbox: list[EmailMessage]
) -> None:
    assert client.get("/api/config").json()["email"] is True
    csrf = signup(client)
    assert len(outbox) == 1 and outbox[0]["To"] == "ada@example.com"
    token = _link_token(outbox[0], "verify-email")
    html_part = outbox[0].get_body(preferencelist=("html",))
    assert html_part is not None
    html = html_part.get_content()
    assert f'href="https://app.example.org/verify-email?token={token}"' in html
    assert "{" not in html  # every placeholder filled
    assert client.post("/api/auth/verify", json={"token": token}).json() == {"verified": True}
    assert client.get("/api/auth/me").json()["user"]["email_verified_at"] is not None
    again = client.post("/api/auth/verify", json={"token": token})
    assert again.status_code == 400  # single use
    # Once confirmed, asking again sends nothing.
    r = client.post("/api/auth/verify/resend", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 202 and len(outbox) == 1


def test_resend_replaces_the_old_link_and_is_rate_limited(
    client: TestClient, outbox: list[EmailMessage]
) -> None:
    csrf = signup(client)
    first = _link_token(outbox[0], "verify-email")
    for _ in range(3):
        r = client.post("/api/auth/verify/resend", headers={"X-CSRF-Token": csrf})
        assert r.status_code == 202
    assert client.post("/api/auth/verify/resend", headers={"X-CSRF-Token": csrf}).status_code == 429
    assert client.post("/api/auth/verify", json={"token": first}).status_code == 400
    latest = _link_token(outbox[-1], "verify-email")
    assert client.post("/api/auth/verify", json={"token": latest}).status_code == 200


def test_password_reset_flow(client: TestClient, outbox: list[EmailMessage]) -> None:
    signup(client)
    other_device = TestClient(client.app)
    other_device.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert other_device.get("/api/auth/me").status_code == 200
    outbox.clear()
    # Unknown and known addresses get the same answer; only the real account gets a mail.
    assert (
        client.post("/api/auth/password/forgot", json={"email": "nobody@example.com"}).status_code
        == 202
    )
    assert (
        client.post("/api/auth/password/forgot", json={"email": "ADA@example.com"}).status_code
        == 202
    )
    assert [m["To"] for m in outbox] == ["ada@example.com"]
    token = _link_token(outbox[0], "reset-password")
    new = "another-long-password"
    r = client.post("/api/auth/password/reset", json={"token": token, "password": new})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email_verified_at"] is not None
    assert other_device.get("/api/auth/me").status_code == 401  # every device signed out
    assert (
        client.post("/api/auth/password/reset", json={"token": token, "password": new}).status_code
        == 400
    )
    old = client.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert old.status_code == 401
    ok = client.post("/api/auth/login", json={"email": "ada@example.com", "password": new})
    assert ok.status_code == 200


def test_expired_reset_link_is_refused(
    client: TestClient, outbox: list[EmailMessage], db: Session
) -> None:
    from hunter_ai.db.models import EmailToken

    signup(client)
    client.post("/api/auth/password/forgot", json={"email": "ada@example.com"})
    token = _link_token(outbox[-1], "reset-password")
    for row in db.scalars(select(EmailToken)):
        row.expires_at = row.expires_at - timedelta(hours=2)
    db.commit()
    r = client.post("/api/auth/password/reset", json={"token": token, "password": "x" * 12})
    assert r.status_code == 400


def test_forgot_password_is_rate_limited(client: TestClient, outbox: list[EmailMessage]) -> None:
    signup(client)
    codes = [
        client.post("/api/auth/password/forgot", json={"email": "ada@example.com"}).status_code
        for _ in range(4)
    ]
    assert codes == [202, 202, 202, 429]
    assert len([m for m in outbox if "Reset" in m["Subject"]]) == 3


def test_mail_failure_does_not_break_signup(
    client: TestClient, outbox: list[EmailMessage], monkeypatch: pytest.MonkeyPatch
) -> None:
    from hunter_ai.core import mailer

    def boom(msg: EmailMessage, settings: object = None) -> None:
        raise OSError("smtp down")

    monkeypatch.setattr(mailer, "deliver", boom)
    signup(client)
    assert client.get("/api/auth/me").status_code == 200
