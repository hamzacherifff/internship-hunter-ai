"""Alembic environment: the database URL comes from the application settings."""

from __future__ import annotations

from alembic import context
from sqlalchemy import Connection

from hunter_ai.core.settings import get_settings
from hunter_ai.db.models import Base
from hunter_ai.db.session import make_engine

target_metadata = Base.metadata


def run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite cannot ALTER columns
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


url = context.config.attributes.get("url") or get_settings().database_url
if context.is_offline_mode():
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(url)
    with engine.connect() as conn:
        run(conn)
    engine.dispose()
