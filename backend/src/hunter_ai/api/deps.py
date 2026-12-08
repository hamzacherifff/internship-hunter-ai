"""Authentication and CSRF dependencies."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from hunter_ai.core.security import CSRF_HEADER, SESSION_COOKIE, same, token_hash
from hunter_ai.core.settings import get_settings
from hunter_ai.db.models import Session as DbSession
from hunter_ai.db.models import User
from hunter_ai.db.session import get_db

Db = Annotated[Session, Depends(get_db)]
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_session(request: Request, db: Db) -> DbSession:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
    row = db.get(DbSession, token_hash(token))
    if row is None or row.expires_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "session expired")
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not same(sent, row.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "missing or invalid CSRF token")
    return row


def current_user(db: Db, session: Annotated[DbSession, Depends(current_session)]) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
CurrentSession = Annotated[DbSession, Depends(current_session)]


class RateLimiter:
    """Sliding-window limit per key (IP + e-mail for sign-in attempts).

    In memory: correct for one API process. Several replicas would need a shared store
    (Redis); documented in docs/SECURITY_MODEL.md."""

    def __init__(self, limit: int, window_s: float) -> None:
        self.limit = limit
        self.window_s = window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, now: float | None = None) -> bool:
        """Record an attempt; False if the key is over its limit."""
        t = time.monotonic() if now is None else now
        q = self.hits[key]
        while q and q[0] <= t - self.window_s:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(t)
        return True

    def reset(self, key: str) -> None:
        self.hits.pop(key, None)


# Sign-in attempts are counted per (client address, e-mail): this protects each account
# even when every visitor reaches the API through one proxy address.
login_limiter = RateLimiter(limit=10, window_s=15 * 60)
signup_limiter = RateLimiter(limit=get_settings().signups_per_hour, window_s=60 * 60)
# E-mails a user can trigger (confirmation resend, password reset), per key and hour.
mail_limiter = RateLimiter(limit=3, window_s=60 * 60)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
