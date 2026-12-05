"""Lightweight, explicit schema migration mechanism.

The project uses SQLite and a single user, so a full Alembic setup would add
more ceremony than value. ``PRAGMA user_version`` records the schema version.
Each future change appends a function to ``MIGRATIONS``; ``run_migrations``
applies only the steps newer than the stored version inside a transaction.

Version 1 is the initial schema and is created from the SQLAlchemy metadata.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import Engine, text

from database.models import Base

SCHEMA_VERSION = 1
MIGRATIONS: dict[int, Callable[[Engine], None]] = {}


def _current_version(engine: Engine) -> int:
    if engine.dialect.name != "sqlite":
        return SCHEMA_VERSION
    with engine.connect() as conn:
        return int(conn.execute(text("PRAGMA user_version")).scalar() or 0)


def _set_version(engine: Engine, version: int) -> None:
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as conn:
        conn.execute(text(f"PRAGMA user_version = {int(version)}"))


def run_migrations(engine: Engine) -> int:
    """Create/upgrade the schema and return the resulting version."""
    Base.metadata.create_all(engine)

    current = _current_version(engine)
    if current < 1:
        _set_version(engine, 1)
        current = 1

    for version in sorted(MIGRATIONS):
        if version > current:
            MIGRATIONS[version](engine)
            _set_version(engine, version)
            current = version
    return current
