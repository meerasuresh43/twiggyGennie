"""Thin shared service helpers connecting MCP tools to the backend commerce services."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

import mcp_server.bootstrap  # noqa: F401
from app.core.errors import TwiggyError
from app.models.user import User
from app.services.auth_service import require_user_by_id
from mcp_server.auth.bearer import get_session_factory, require_mcp_user_id


def open_db_and_user() -> tuple[Session, User]:
    """Open a DB session and load the authenticated User bound to this MCP call."""
    user_id = require_mcp_user_id()
    db = get_session_factory()()
    try:
        user = require_user_by_id(db, user_id)
        return db, user
    except Exception:
        db.close()
        raise


def domain_error_dict(exc: TwiggyError) -> dict[str, Any]:
    """Convert a domain exception into a safe, structured MCP tool error response."""
    return {
        "ok": False,
        "error_code": exc.error_code,
        "message": exc.message,
    }
