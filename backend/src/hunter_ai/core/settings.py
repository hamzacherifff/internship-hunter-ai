"""Application settings, read from environment variables (prefix `HUNTER_`) or `.env`.

No secret has a default value that would work in production: `HUNTER_ENV=production`
refuses to start with SQLite or with insecure cookies (see `check_production`).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HUNTER_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    # SQLite works for development and unit tests; production uses Postgres + pgvector.
    database_url: str = "sqlite:///./hunter.db"

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v: str) -> str:
        # Hosting providers hand out "postgres://" or "postgresql://" URLs; SQLAlchemy needs
        # the driver name (psycopg 3) to be explicit.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    # Origins allowed to call the API with cookies (the Next.js frontend).
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    cookie_secure: bool = False  # True behind HTTPS (required in production)
    session_days: int = Field(default=14, ge=1, le=90)
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)
    # Semantic search is optional: "none" keeps the lexical engine only.
    embedding_backend: Literal["none", "fastembed"] = "none"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dim: int = 384
    # Ingestion politeness: at most this many concurrent requests per host.
    ingest_per_host: int = Field(default=2, ge=1, le=8)
    ingest_timeout_s: float = 20.0
    ingest_min_interval_s: float = Field(default=0.25, ge=0, le=10)  # per host
    ingest_stale_hours: float = Field(default=6, ge=0)  # a fresher source is skipped
    user_agent: str = "hunter-ai/0.1 (+https://github.com/hamzacherifff/internship-hunter-ai)"
    # Self-service sign-up can be closed on a public demo instance.
    allow_signup: bool = True
    warm_caches: bool = True  # pre-analyse postings at start-up (first request faster)
    # Reverse proxies whose X-Forwarded-For header is trusted (comma-separated IPs or CIDR
    # networks). The bundled Next.js proxy forwards the client's header unchanged and does
    # not append the client address, so trusting it would let clients choose their IP:
    # set this only to a proxy that appends the real address (docs/DEPLOYMENT.md).
    forwarded_allow_ips: str = "127.0.0.1,::1"
    # Sign-ups per client address and hour. Behind a proxy that hides client addresses,
    # every visitor shares one address: this is then a site-wide limit.
    signups_per_hour: int = Field(default=30, ge=1)

    # E-mail (account confirmation, password reset) through any SMTP provider. Unset host
    # = no e-mail: accounts still work, and the interface hides what needs e-mail.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    # "starttls" (port 587), "ssl" (implicit TLS, port 465), or "none": only for a local
    # development server such as Mailpit in docker-compose.yml.
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    mail_from: str = ""  # e.g. "Internship Hunter <no-reply@example.org>"
    # Public address of the web app, used to build the links sent by e-mail.
    public_url: str = "http://localhost:3000"

    @property
    def mail_enabled(self) -> bool:
        return bool(self.smtp_host and self.mail_from)

    def check_production(self) -> None:
        if self.env != "production":
            return
        if self.database_url.startswith("sqlite"):
            raise RuntimeError("production requires PostgreSQL (HUNTER_DATABASE_URL)")
        if not self.cookie_secure:
            raise RuntimeError("production requires HUNTER_COOKIE_SECURE=true (HTTPS)")

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgresql", "postgres"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
