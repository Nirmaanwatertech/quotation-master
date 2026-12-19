from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine

from config.settings import DATABASE_URL

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        kwargs = {"pool_pre_ping": True}
        if DATABASE_URL.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(DATABASE_URL, **kwargs)
        if DATABASE_URL.startswith("sqlite"):

            @event.listens_for(_engine, "connect")
            def _fk_on(dbapi_conn, _):
                dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return _engine


@contextmanager
def transaction():
    """Yields a connection inside a transaction (commit on success)."""
    with get_engine().begin() as conn:
        yield conn


def init_schema() -> None:
    from database.tables import metadata

    engine = get_engine()
    metadata.create_all(engine)

    # Migrations: check and alter any missing columns in existing tables
    with engine.begin() as conn:
        insp = inspect(conn)
        # Check users table columns
        user_cols = {c["name"] for c in insp.get_columns("users")}
        if "updated_at" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN updated_at TIMESTAMP"))
