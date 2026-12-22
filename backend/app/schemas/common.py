"""Common Pydantic response schemas shared across API endpoints."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class HealthResponse(BaseModel):
    """Health check response returned by GET /api/health."""

    status: str
    app_name: str
    version: str
    environment: str
    database_connected: bool
    restaurants_count: int
    dishes_count: int
    timestamp_utc: str


class PaginatedResponse(BaseModel, Generic[T]):
    """Consistent paginated list envelope."""

    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_pages: int = Field(ge=0)
    message: str | None = None
