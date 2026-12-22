"""Database schema initialization helper."""

from __future__ import annotations

from sqlalchemy import Engine

from app import models  # noqa: F401  -- ensure all ORM tables are registered on Base.metadata
from app.database.base import Base
from app.database.session import engine as default_engine


def init_db(target_engine: Engine | None = None) -> None:
    """Create all database tables if they do not already exist."""
    Base.metadata.create_all(bind=target_engine or default_engine)
