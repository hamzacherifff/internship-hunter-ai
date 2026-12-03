"""Shared fixtures: a fresh database per test.

SQLite by default (fast, nothing to install). With HUNTER_TEST_DATABASE_URL pointing to a
PostgreSQL + pgvector server (see docker-compose.yml), the WHOLE suite runs against it:
that is the integration test run by CI.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import make_url, text
from sqlalchemy.orm import Session

from hunter_ai.db.models import Base
from hunter_ai.db.session import make_engine

PG_URL = os.environ.get("HUNTER_TEST_DATABASE_URL", "")
# The PostgreSQL fixture drops every table: refuse a database that is not clearly a test
# one, so that pointing this variable at a real database cannot erase it.
if PG_URL and "test" not in make_url(PG_URL).database.lower():  # type: ignore[union-attr]
    raise SystemExit(
        "HUNTER_TEST_DATABASE_URL must name a dedicated test database (its name must contain"
        " 'test'): the tests drop all tables."
    )
# The API's start-up warm-up thread opens the configured database: never in tests.
os.environ["HUNTER_WARM_CACHES"] = "false"


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return PG_URL or f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def db(db_url: str) -> Iterator[Session]:
    engine = make_engine(db_url)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    if engine.dialect.name == "postgresql":
        Base.metadata.drop_all(engine)
    engine.dispose()
