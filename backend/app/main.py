"""FastAPI application entry point for Twiggy Genie Commerce API."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.database.init_db import init_db
from app.database.seed import seed_database
from app.database.session import SessionLocal
from app.routers import auth, cart, health, orders, restaurants, recommendations


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize DB tables and idempotently seed dataset on startup."""
    settings = get_settings()
    settings.validate_runtime_security()
    init_db()
    if settings.auto_seed_on_startup:
        with SessionLocal() as db:
            seed_database(db)
    yield


def create_app() -> FastAPI:
    """Application factory creating and configuring the FastAPI instance."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Production-minded food ordering backend for Twiggy Genie "
            "(AccioJob India AI Open 2026). All safety, allergen, pricing, "
            "and order-confirmation rules are enforced server-side."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    prefix = settings.api_prefix
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.auth_router, prefix=prefix)
    app.include_router(auth.profile_router, prefix=prefix)
    app.include_router(restaurants.router, prefix=prefix)
    app.include_router(cart.router, prefix=prefix)
    app.include_router(orders.router, prefix=prefix)
    app.include_router(recommendations.router, prefix=prefix)

    return app


app = create_app()
