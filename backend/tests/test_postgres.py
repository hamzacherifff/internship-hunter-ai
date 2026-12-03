"""PostgreSQL-only checks: Alembic migrations and pgvector nearest-neighbour search.

Skipped unless HUNTER_TEST_DATABASE_URL is set (CI sets it; locally: docker compose up db).
"""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from hunter_ai.cli import BACKEND_DIR
from hunter_ai.db.models import Base, Job
from hunter_ai.db.session import make_engine
from hunter_ai.ingestion.normalize import canonical_key
from tests.conftest import PG_URL

pytestmark = pytest.mark.skipif(not PG_URL, reason="HUNTER_TEST_DATABASE_URL not set")


def _alembic() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["url"] = PG_URL
    return cfg


def test_migrations_upgrade_match_models_and_downgrade() -> None:
    engine = make_engine(PG_URL)
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    command.upgrade(_alembic(), "head")
    tables = set(inspect(engine).get_table_names())
    assert {"users", "jobs", "job_sources", "applications"} <= tables
    command.check(_alembic())  # raises if models and migrations differ
    with engine.connect() as conn:
        kind = conn.execute(
            text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid = 'jobs'::regclass AND attname = 'embedding'"
            )
        ).scalar()
    assert kind == "vector(384)"
    command.downgrade(_alembic(), "base")
    assert "jobs" not in inspect(engine).get_table_names()
    engine.dispose()


def test_pgvector_nearest_neighbours(db: Session) -> None:
    def vec(i: int) -> list[float]:
        v = [0.0] * 384
        v[i] = 1.0
        return v

    for i in range(3):
        db.add(Job(canonical_key=canonical_key("C", f"t{i}", ""), company_name="C", title=f"t{i}",
                   embedding=vec(i)))  # fmt: skip
    db.commit()
    query = str(vec(2))
    rows = db.execute(
        text("SELECT title FROM jobs ORDER BY embedding <=> CAST(:q AS vector) LIMIT 2"),
        {"q": query},
    ).all()
    assert rows[0][0] == "t2"
    job = db.query(Job).filter_by(title="t1").one()
    assert job.embedding is not None and job.embedding[1] == 1.0  # round-trips as floats
