"""Health endpoint checking API status, DB connectivity, and seeded counts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.dependencies.db import get_db
from app.models.catalog import Dish, Restaurant
from app.schemas.common import HealthResponse
from app.utils.time import utc_now

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Service and database health check")
def health_check(db: Session = Depends(get_db)):
    """Verify API availability, SQLite connectivity, and catalog seed counts."""
    settings = get_settings()
    try:
        db.execute(text("SELECT 1"))
        r_count = int(db.scalar(select(func.count(Restaurant.id))) or 0)
        d_count = int(db.scalar(select(func.count(Dish.id))) or 0)
        payload = HealthResponse(
            status="ok",
            app_name=settings.app_name,
            version=settings.app_version,
            environment=settings.app_env,
            database_connected=True,
            restaurants_count=r_count,
            dishes_count=d_count,
            timestamp_utc=utc_now().isoformat(),
        )
        return payload
    except Exception:
        payload = HealthResponse(
            status="degraded",
            app_name=settings.app_name,
            version=settings.app_version,
            environment=settings.app_env,
            database_connected=False,
            restaurants_count=0,
            dishes_count=0,
            timestamp_utc=utc_now().isoformat(),
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )
