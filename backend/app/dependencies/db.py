"""Database session dependency re-exported for FastAPI routers."""

from app.database.session import get_db

__all__ = ["get_db"]
