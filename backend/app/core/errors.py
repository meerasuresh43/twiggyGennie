"""Centralized application exceptions and FastAPI error handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class TwiggyError(Exception):
    """Base domain exception with HTTP status code and machine-readable code."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "TWIGGY_ERROR"

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        self.details = details or {}


class NotFoundError(TwiggyError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "NOT_FOUND"


class BadRequestError(TwiggyError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "BAD_REQUEST"


class ConflictError(TwiggyError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CONFLICT"


class UnauthorizedError(TwiggyError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "UNAUTHORIZED"


class ForbiddenError(TwiggyError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "FORBIDDEN"


class SafetyViolationError(TwiggyError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "SAFETY_VIOLATION"


class RestaurantClosedError(TwiggyError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "RESTAURANT_CLOSED"


class ConfirmationRequiredError(TwiggyError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CONFIRMATION_REQUIRED"


def _error_payload(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details:
        payload["error"]["details"] = details
    return payload


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON error handlers to the FastAPI app."""

    @app.exception_handler(TwiggyError)
    async def twiggy_error_handler(_request: Request, exc: TwiggyError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.error_code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Return sanitized field-level validation issues without leaking internal objects
        issues = [
            {
                "field": ".".join(str(part) for part in err.get("loc", [])),
                "message": err.get("msg", "Invalid value"),
                "type": err.get("type", "validation_error"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_error_payload(
                "VALIDATION_ERROR",
                "Request validation failed.",
                {"issues": issues},
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, _exc: Exception) -> JSONResponse:
        # Never expose tracebacks or secrets to callers
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(
                "INTERNAL_SERVER_ERROR",
                "An unexpected internal error occurred.",
            ),
        )
