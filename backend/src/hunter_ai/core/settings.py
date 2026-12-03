"""Application settings, read from environment variables (prefix `HUNTER_`) or `.env`.

No secret has a default value that would work in production: `HUNTER_ENV=production`
refuses to start with SQLite or with insecure cookies (see `check_production`).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HUNTER_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    # SQLite works for development and unit tests; production uses Postgres + pgvector.
    database_url: str = "sqlite:///./hunter.db"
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
    user_agent: str = "hunter-ai/0.1 (+https://github.com/hamzacherifff/internship-hunter-ai)"
    # Self-service sign-up can be closed on a public demo instance.
    allow_signup: bool = True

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
