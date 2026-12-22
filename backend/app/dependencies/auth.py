"""FastAPI authentication dependencies extracting the current user from Bearer JWT."""

from __future__ import annotations

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import UnauthorizedError
from app.core.security import decode_access_token
from app.dependencies.db import get_db
from app.models.user import User

_bearer_scheme = HTTPBearer(auto_error=False)


def get_user_from_token(db: Session, token: str) -> User:
    """Resolve and verify a User from a raw JWT string (shared by REST and MCP)."""
    payload = decode_access_token(token)
    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError, TypeError) as exc:
        raise UnauthorizedError("Invalid token subject.", error_code="INVALID_TOKEN") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("Account not found or inactive.", error_code="UNAUTHORIZED")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Require a valid Authorization: Bearer <JWT> header and return the User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedError(
            "Authentication required. Provide Authorization: Bearer <token>.",
            error_code="AUTH_REQUIRED",
        )
    return get_user_from_token(db, credentials.credentials)
