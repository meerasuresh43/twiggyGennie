"""Per-request user authentication context and ASGI Bearer JWT middleware for MCP.

Every /mcp request MUST supply a valid `Authorization: Bearer <USER_JWT>` header.
The authenticated user_id is stored inside a Python ContextVar isolated per async
request so concurrent requests can never leak cart/order access across users.
"""

from __future__ import annotations

import contextvars
import json
from collections.abc import Callable

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

import mcp_server.bootstrap  # noqa: F401
from app.core.errors import UnauthorizedError
from app.database.session import SessionLocal
from app.dependencies.auth import get_user_from_token

current_mcp_user_id: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "current_mcp_user_id", default=None
)


def get_session_factory() -> Callable:
    """Return the active SQLAlchemy sessionmaker (overridable in isolated tests)."""
    return _session_factory_override or SessionLocal


_session_factory_override: Callable | None = None


def set_session_factory_override(factory: Callable | None) -> None:
    """Allow automated tests to point the MCP server at an isolated SQLite test DB."""
    global _session_factory_override
    _session_factory_override = factory


def require_mcp_user_id() -> int:
    """Return the authenticated user_id bound to the current MCP tool call."""
    user_id = current_mcp_user_id.get()
    if user_id is None:
        raise UnauthorizedError(
            "MCP request is not authenticated. Provide Authorization: Bearer <USER_TOKEN>.",
            error_code="AUTH_REQUIRED",
        )
    return user_id


class MCPBearerAuthMiddleware:
    """Pure ASGI middleware enforcing Bearer JWT auth on the /mcp endpoint.

    Using pure ASGI (instead of BaseHTTPMiddleware) avoids breaking
    Streamable HTTP / SSE streaming responses.
    """

    def __init__(self, app: ASGIApp, *, protected_prefix: str = "/mcp") -> None:
        self.app = app
        self.protected_prefix = protected_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if path != self.protected_prefix and not path.startswith(self.protected_prefix + "/"):
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            response = JSONResponse(
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
                content={
                    "error": {
                        "code": "AUTH_REQUIRED",
                        "message": "Missing Authorization: Bearer <USER_TOKEN> header.",
                    }
                },
            )
            await response(scope, receive, send)
            return

        token = auth_header[7:].strip()
        if not token:
            response = JSONResponse(
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
                content={
                    "error": {
                        "code": "AUTH_REQUIRED",
                        "message": "Bearer token is empty.",
                    }
                },
            )
            await response(scope, receive, send)
            return

        session_factory = get_session_factory()
        try:
            with session_factory() as db:
                user = get_user_from_token(db, token)
                user_id = user.id
        except UnauthorizedError as exc:
            response = JSONResponse(
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
                content={"error": {"code": exc.error_code, "message": exc.message}},
            )
            await response(scope, receive, send)
            return
        except Exception:
            response = JSONResponse(
                status_code=500,
                content=json.loads(
                    json.dumps(
                        {
                            "error": {
                                "code": "AUTH_INTERNAL_ERROR",
                                "message": "Unable to verify authentication token.",
                            }
                        }
                    )
                ),
            )
            await response(scope, receive, send)
            return

        ctx_token = current_mcp_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_mcp_user_id.reset(ctx_token)
