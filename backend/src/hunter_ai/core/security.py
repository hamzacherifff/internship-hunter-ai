"""Passwords, session tokens and CSRF protection.

- Passwords are hashed with Argon2id (memory-hard: slow to brute-force on GPUs).
- A session token is 32 random bytes sent to the browser in an HttpOnly cookie. The database
  stores only its SHA-256 hash: a leaked database does not leak usable sessions.
- CSRF: the cookie is sent automatically by the browser, even on requests forged by another
  site. Every state-changing request must therefore also send the session's CSRF token in an
  `X-CSRF-Token` header, which another site cannot read (same-origin policy). Cookies are
  also `SameSite=Lax`, a second layer.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id with OWASP's recommended setting (19 MiB, 2 passes, 1 lane). The library's
# default (64 MiB, 3 passes, 4 lanes) took about a second per sign-up on a free hosting
# CPU. Existing hashes keep working; they are upgraded at the next sign-in (needs_rehash).
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

SESSION_COOKIE = "hunter_session"
CSRF_HEADER = "X-CSRF-Token"
MIN_PASSWORD = 10
MAX_PASSWORD = 256  # bounds hashing time


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


# A fixed hash, verified when the e-mail is unknown, so that "unknown user" and "wrong
# password" take the same time (no user enumeration through response time).
DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def same(a: str, b: str) -> bool:
    """Constant-time comparison (no timing leak on how many characters match)."""
    return hmac.compare_digest(a.encode(), b.encode())
