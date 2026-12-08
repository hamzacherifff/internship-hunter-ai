"""HTTP routes. Every route except sign-up, sign-in, the e-mail link routes and health
requires a session; every
state-changing route also requires the CSRF header (enforced in `deps.current_session`).
Users only ever see their own profile, resumes, feedback and applications: every query on
personal data filters on the signed-in user's id."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import delete, func, select, text

from hunter_ai.api import schemas as s
from hunter_ai.api.deps import (
    CurrentSession,
    CurrentUser,
    Db,
    client_ip,
    login_limiter,
    mail_limiter,
    signup_limiter,
)
from hunter_ai.core import mailer
from hunter_ai.core.security import (
    DUMMY_HASH,
    SESSION_COOKIE,
    hash_password,
    needs_rehash,
    new_token,
    token_hash,
    verify_password,
)
from hunter_ai.core.settings import get_settings
from hunter_ai.db.models import (
    Application,
    ApplicationEvent,
    Company,
    EmailToken,
    Feedback,
    Job,
    Profile,
    Resume,
    Source,
    User,
    now,
)
from hunter_ai.db.models import Session as DbSession
from hunter_ai.resume.parse import ResumeError, parse_resume
from hunter_ai.services import analytics, recommendations

router = APIRouter(prefix="/api")


@router.get("/ping", tags=["meta"])
def ping() -> dict[str, str]:
    """Wakes a sleeping free-tier instance without touching the database."""
    return {"status": "ok"}


@router.get("/config", tags=["meta"])
def config() -> dict[str, bool]:
    """What this instance offers, so the interface hides what is not available."""
    settings = get_settings()
    return {"email": settings.mail_enabled, "signup": settings.allow_signup}


@router.get("/healthz", tags=["meta"])
def healthz(db: Db) -> dict[str, Any]:
    db.execute(text("SELECT 1"))
    jobs = db.scalar(select(func.count()).select_from(Job).where(Job.expired_at.is_(None)))
    return {"status": "ok", "active_jobs": jobs}


# ------------------------------------------------------------------ auth


def _start_session(db: Db, user: User, response: Response) -> s.SessionOut:
    settings = get_settings()
    token, csrf = new_token(), new_token()
    db.add(
        DbSession(
            token_hash=token_hash(token),
            user_id=user.id,
            csrf_token=csrf,
            expires_at=now() + timedelta(days=settings.session_days),
        )
    )
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,  # unreadable by JavaScript: an XSS cannot steal it
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return s.SessionOut(user=s.UserOut.model_validate(user), csrf_token=csrf)


@router.post("/auth/signup", status_code=201, tags=["auth"])
def signup(
    body: s.SignUp,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Db,
) -> s.SessionOut:
    if not get_settings().allow_signup:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "sign-up is closed on this instance")
    if not signup_limiter.hit(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many sign-ups")
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        # Explicit message: the sign-up form must tell users. Enumeration is limited by the
        # rate limit above.
        raise HTTPException(status.HTTP_409_CONFLICT, "an account already uses this e-mail")
    user = User(email=email, password_hash=hash_password(body.password))
    user.display_name = body.display_name.strip()
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id))
    out = _start_session(db, user, response)
    _send_verification(db, user, background)
    return out


@router.post("/auth/login", tags=["auth"])
def login(body: s.Credentials, request: Request, response: Response, db: Db) -> s.SessionOut:
    email = body.email.lower()
    key = f"{client_ip(request)}|{email}"
    if not login_limiter.hit(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts, retry later")
    user = db.scalar(select(User).where(User.email == email))
    # Same work whether or not the account exists (no timing-based enumeration).
    ok = verify_password(user.password_hash if user else DUMMY_HASH, body.password)
    if user is None or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong e-mail or password")
    login_limiter.reset(key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    return _start_session(db, user, response)


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(session: CurrentSession, response: Response, db: Db) -> None:
    db.delete(session)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


# ------------------------------------------------------------------ e-mail links

VERIFY_HOURS = 48
RESET_HOURS = 1


def _issue_token(db: Db, user: User, purpose: str, hours: int) -> str:
    """New single-use token; any older token of the same purpose stops working."""
    db.execute(
        delete(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose)
    )
    token = new_token()
    db.add(
        EmailToken(
            token_hash=token_hash(token),
            user_id=user.id,
            purpose=purpose,
            expires_at=now() + timedelta(hours=hours),
        )
    )
    db.commit()
    return token


def _use_token(db: Db, token: str, purpose: str) -> User:
    row = db.get(EmailToken, token_hash(token))
    if row is None or row.purpose != purpose or row.expires_at < now():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "this link is invalid or has expired")
    user = db.get(User, row.user_id)
    db.delete(row)  # single use
    if user is None:
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "this link is invalid or has expired")
    return user


def _send_verification(db: Db, user: User, background: BackgroundTasks) -> None:
    settings = get_settings()
    if not settings.mail_enabled or user.email_verified_at is not None:
        return
    token = _issue_token(db, user, "verify", VERIFY_HOURS)
    url = f"{settings.public_url.rstrip('/')}/verify-email?token={token}"
    background.add_task(
        mailer.send, mailer.verification_message(user.email, user.display_name, url)
    )


@router.post("/auth/verify", tags=["auth"])
def verify_email(body: s.TokenIn, db: Db) -> dict[str, bool]:
    """Opened from the confirmation e-mail: the token itself proves who is asking."""
    user = _use_token(db, body.token, "verify")
    if user.email_verified_at is None:
        user.email_verified_at = now()
    db.commit()
    return {"verified": True}


@router.post("/auth/verify/resend", status_code=202, tags=["auth"])
def resend_verification(user: CurrentUser, background: BackgroundTasks, db: Db) -> None:
    if not get_settings().mail_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "e-mail is not configured")
    if not mail_limiter.hit(f"verify|{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many e-mails, retry later")
    _send_verification(db, user, background)


@router.post("/auth/password/forgot", status_code=202, tags=["auth"])
def forgot_password(
    body: s.EmailOnly, request: Request, background: BackgroundTasks, db: Db
) -> None:
    """Same answer whether or not the account exists: no way to test which e-mails have
    an account. Limited per address and per client, so it cannot be used to flood a
    mailbox."""
    settings = get_settings()
    if not settings.mail_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "e-mail is not configured")
    email = body.email.lower()
    if not mail_limiter.hit(f"reset|{email}") or not mail_limiter.hit(
        f"reset-ip|{client_ip(request)}"
    ):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many requests, retry later")
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return
    token = _issue_token(db, user, "reset", RESET_HOURS)
    url = f"{settings.public_url.rstrip('/')}/reset-password?token={token}"
    background.add_task(mailer.send, mailer.reset_message(user.email, url))


@router.post("/auth/password/reset", tags=["auth"])
def reset_password(body: s.PasswordReset, response: Response, db: Db) -> s.SessionOut:
    """Sets the new password, signs out every device, and signs this browser in."""
    user = _use_token(db, body.token, "reset")
    user.password_hash = hash_password(body.password)
    if user.email_verified_at is None:
        user.email_verified_at = now()  # the link reached their inbox
    db.execute(delete(DbSession).where(DbSession.user_id == user.id))
    return _start_session(db, user, response)


@router.get("/auth/me", tags=["auth"])
def me(user: CurrentUser, session: CurrentSession) -> s.SessionOut:
    return s.SessionOut(user=s.UserOut.model_validate(user), csrf_token=session.csrf_token)


@router.get("/account/export", tags=["account"])
def export_account(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Everything stored about the user, as JSON (right of access / portability)."""
    profile = db.get(Profile, user.id)
    return {
        "user": s.UserOut.model_validate(user).model_dump(mode="json"),
        "profile": s.ProfileOut.model_validate(profile).model_dump(mode="json")
        if profile
        else None,
        "resumes": [
            {"filename": r.filename, "uploaded_at": r.uploaded_at.isoformat(), "text": r.text}
            for r in db.scalars(select(Resume).where(Resume.user_id == user.id))
        ],
        "feedback": [
            {"job_id": f.job_id, "label": f.label, "at": f.created_at.isoformat()}
            for f in db.scalars(select(Feedback).where(Feedback.user_id == user.id))
        ],
        "applications": [
            s.ApplicationOut.model_validate(a).model_dump(mode="json")
            for a in db.scalars(select(Application).where(Application.user_id == user.id))
        ],
    }


@router.delete("/account", status_code=204, tags=["account"])
def delete_account(user: CurrentUser, response: Response, db: Db) -> None:
    """Deletes the user and, by cascade, every personal row (sessions included)."""
    for model in (DbSession, EmailToken, Profile, Resume, Feedback, Application):
        db.execute(delete(model).where(model.user_id == user.id))
    db.delete(user)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


# ------------------------------------------------------------------ profile and resume


def _profile(db: Db, user: User) -> Profile:
    profile = db.get(Profile, user.id)
    if profile is None:
        profile = Profile(user_id=user.id)
        db.add(profile)
        db.flush()
    return profile


@router.get("/profile", tags=["profile"])
def get_profile(user: CurrentUser, db: Db) -> s.ProfileOut:
    return s.ProfileOut.model_validate(_profile(db, user))


@router.put("/profile", tags=["profile"])
def put_profile(body: s.ProfileIn, user: CurrentUser, db: Db) -> s.ProfileOut:
    profile = _profile(db, user)
    for key, value in body.model_dump().items():
        setattr(profile, key, value)
    profile.updated_at = now()
    db.commit()
    return s.ProfileOut.model_validate(profile)


def _resume_out(r: Resume, languages: list[str], warnings: list[str]) -> s.ResumeOut:
    return s.ResumeOut(
        id=r.id,
        filename=r.filename,
        uploaded_at=r.uploaded_at,
        skills=r.skills,
        languages=languages,
        sections=sorted(r.sections),
        warnings=warnings,
        characters=len(r.text),
    )


@router.post("/resumes", status_code=201, tags=["profile"])
def upload_resume(file: UploadFile, user: CurrentUser, db: Db) -> s.ResumeOut:
    # A plain `def`: FastAPI runs it in a worker thread, so parsing a large or crafted PDF
    # (CPU-bound) cannot block the event loop that serves every other request.
    limit = get_settings().max_upload_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "file too large")
    name = (file.filename or "resume").replace("\\", "/").split("/")[-1][:255]
    try:
        parsed = parse_resume(data, name)
    except ResumeError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    resume = Resume(
        user_id=user.id,
        filename=name,
        text=parsed.text,
        sections=parsed.sections,
        skills=parsed.skills,
    )
    db.add(resume)
    db.commit()
    return _resume_out(resume, parsed.languages, parsed.warnings)


@router.get("/resumes", tags=["profile"])
def list_resumes(user: CurrentUser, db: Db) -> list[s.ResumeOut]:
    rows = db.scalars(
        select(Resume).where(Resume.user_id == user.id).order_by(Resume.uploaded_at.desc())
    )
    return [_resume_out(r, [], []) for r in rows]


@router.delete("/resumes/{resume_id}", status_code=204, tags=["profile"])
def delete_resume(resume_id: str, user: CurrentUser, db: Db) -> None:
    r = db.get(Resume, resume_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    db.delete(r)
    db.commit()


# ------------------------------------------------------------------ jobs and recommendations


@router.get("/jobs", tags=["jobs"])
def list_jobs(
    user: CurrentUser,
    db: Db,
    q: Annotated[str, Query(max_length=100)] = "",
    country: Annotated[str | None, Query(max_length=2)] = None,
    include_expired: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    query = select(Job)
    if not include_expired:
        query = query.where(Job.expired_at.is_(None))
    if country:
        query = query.where(Job.country == country.upper())
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(Job.title.ilike(like) | Job.company_name.ilike(like))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Job.first_seen.desc()).offset(offset).limit(limit))
    return {"total": total, "items": [s.JobOut.model_validate(j) for j in rows]}


@router.get("/jobs/{job_id}", tags=["jobs"])
def get_job(job_id: str, user: CurrentUser, db: Db) -> s.JobDetail:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    base = s.JobOut.model_validate(job).model_dump()
    return s.JobDetail(
        **base,
        description=job.description,
        sources=sorted(link.external_id.split(":")[0] for link in job.sources),
    )


@router.get("/recommendations", tags=["jobs"])
def get_recommendations(
    user: CurrentUser,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    country: Annotated[str | None, Query(max_length=2)] = None,
) -> list[s.RecommendationOut]:
    ranked = recommendations(db, _profile(db, user), limit=limit, country=country)
    return [
        s.RecommendationOut(
            job=s.JobOut.model_validate(r.job),
            score=r.rec.score,
            confidence=r.rec.confidence,
            breakdown=r.rec.breakdown,
            matched_skills=r.rec.matched_skills,
            learning_skills=r.rec.learning_skills,
            missing_skills=r.rec.missing_skills,
            checks=[
                s.CheckOut(
                    name=c.name,
                    verdict=c.verdict,
                    detail=c.detail,
                    evidence=c.evidence,
                    hard=c.hard,
                )
                for c in r.rec.checks
            ],
            explanation=r.rec.explanation,
            feedback=r.feedback,
        )
        for r in ranked
    ]


@router.put("/jobs/{job_id}/feedback", status_code=204, tags=["jobs"])
def put_feedback(job_id: str, body: s.FeedbackIn, user: CurrentUser, db: Db) -> None:
    if db.get(Job, job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    row = db.scalar(select(Feedback).where(Feedback.user_id == user.id, Feedback.job_id == job_id))
    if row is None:
        db.add(Feedback(user_id=user.id, job_id=job_id, label=body.label))
    else:
        row.label, row.created_at = body.label, now()
    db.commit()


@router.delete("/jobs/{job_id}/feedback", status_code=204, tags=["jobs"])
def delete_feedback(job_id: str, user: CurrentUser, db: Db) -> None:
    db.execute(delete(Feedback).where(Feedback.user_id == user.id, Feedback.job_id == job_id))
    db.commit()


# ------------------------------------------------------------------ applications


def _own_application(db: Db, user: User, app_id: str) -> Application:
    a = db.get(Application, app_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return a


@router.get("/applications", tags=["applications"])
def list_applications(user: CurrentUser, db: Db) -> list[s.ApplicationOut]:
    rows = db.scalars(
        select(Application)
        .where(Application.user_id == user.id)
        .order_by(Application.updated_at.desc())
    )
    return [s.ApplicationOut.model_validate(a) for a in rows]


@router.post("/applications", status_code=201, tags=["applications"])
def create_application(body: s.ApplicationIn, user: CurrentUser, db: Db) -> s.ApplicationOut:
    company, title, url = body.company.strip(), body.title.strip(), body.url
    if body.job_id:
        job = db.get(Job, body.job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
        company, title, url = company or job.company_name, title or job.title, url or job.url
    if not company or not title:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "company and title required")
    a = Application(
        user_id=user.id,
        job_id=body.job_id,
        company=company,
        title=title,
        url=url,
        status=body.status,
        notes=body.notes,
    )
    a.events.append(ApplicationEvent(status=body.status))
    db.add(a)
    db.commit()
    return s.ApplicationOut.model_validate(a)


@router.patch("/applications/{app_id}", tags=["applications"])
def update_application(
    app_id: str, body: s.ApplicationPatch, user: CurrentUser, db: Db
) -> s.ApplicationOut:
    a = _own_application(db, user, app_id)
    if body.status and body.status != a.status:
        a.status = body.status
        a.events.append(ApplicationEvent(status=body.status, note=body.event_note))
    if body.notes is not None:
        a.notes = body.notes
    a.updated_at = now()
    db.commit()
    return s.ApplicationOut.model_validate(a)


@router.delete("/applications/{app_id}", status_code=204, tags=["applications"])
def delete_application(app_id: str, user: CurrentUser, db: Db) -> None:
    db.delete(_own_application(db, user, app_id))
    db.commit()


@router.get("/analytics", tags=["applications"])
def get_analytics(user: CurrentUser, db: Db) -> dict[str, Any]:
    apps = list(db.scalars(select(Application).where(Application.user_id == user.id)))
    feedback = db.scalars(select(Feedback.label).where(Feedback.user_id == user.id)).all()
    out = analytics(apps)
    out["feedback"] = {k: feedback.count(k) for k in ("like", "dislike", "hide")}
    return out


# ------------------------------------------------------------------ market


@router.get("/companies", tags=["market"])
def list_companies(
    user: CurrentUser,
    db: Db,
    startups_only: bool = False,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[s.CompanyOut]:
    open_jobs = (
        select(Job.company_id, func.count().label("n"))
        .where(Job.expired_at.is_(None))
        .group_by(Job.company_id)
        .subquery()
    )
    query = select(Company, func.coalesce(open_jobs.c.n, 0)).outerjoin(
        open_jobs, open_jobs.c.company_id == Company.id
    )
    if startups_only:
        query = query.where(Company.is_startup.is_(True))
    if q.strip():
        query = query.where(Company.name.ilike(f"%{q.strip()}%"))
    rows = db.execute(query.order_by(func.coalesce(open_jobs.c.n, 0).desc()).limit(limit))
    out = []
    for company, n in rows:
        item = s.CompanyOut.model_validate(company)
        item.open_internships = int(n)
        out.append(item)
    return out


@router.get("/sources", tags=["market"])
def list_sources(user: CurrentUser, db: Db) -> list[s.SourceOut]:
    rows = db.scalars(select(Source).order_by(Source.kind, Source.slug))
    return [s.SourceOut.model_validate(x) for x in rows]
