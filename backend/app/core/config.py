"""Centralized application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Repository root: backend/app/core/config.py -> parents[3]
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH = REPO_ROOT / "backend" / "twiggy_genie.db"
DEFAULT_DATASET_DIR = REPO_ROOT / "dataset" / "extracted" / "twiggy_genie_v1"
ENV_FILE = REPO_ROOT / "backend" / ".env"


class Settings(BaseSettings):
    """Application settings with safe local defaults.

    All monetary settings are stored as integer paise (1 INR = 100 paise)
    to prevent floating-point rounding bugs.
    """

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "Twiggy Genie Commerce API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = True
    api_prefix: str = "/api"

    # Database & dataset
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    dataset_dir: str = str(DEFAULT_DATASET_DIR)

    # CORS (comma-separated string in .env)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Seed on startup (disable in unit tests that manage their own DB)
    auto_seed_on_startup: bool = True

    # Commerce pricing assumptions (integer paise)
    delivery_fee_paise: int = 2900
    free_delivery_threshold_paise: int = 49900
    gst_percent: int = 5
    high_value_threshold_paise: int = 200000

    # ETA calculation assumptions
    delivery_speed_kmh: float = 20.0
    pickup_buffer_minutes: int = 5

    # Security / JWT (Day 2+)
    jwt_secret_key: str = "dev-only-insecure-secret-change-me-in-env-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    order_confirmation_expire_minutes: int = 10

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_dataset_dir(self) -> Path:
        path = Path(self.dataset_dir)
        if not path.is_absolute():
            path = REPO_ROOT / path
        return path

    @property
    def resolved_database_url(self) -> str:
        """Resolve relative SQLite URLs against backend/ so API and MCP share one DB.

        Prevents split-brain DB files when uvicorn is launched from repo root vs backend/.
        """
        url = self.database_url
        if url.startswith("sqlite:///") and ":memory:" not in url:
            raw_path = url.removeprefix("sqlite:///")
            path = Path(raw_path)
            if not path.is_absolute():
                path = (REPO_ROOT / "backend" / path).resolve()
            return f"sqlite:///{path.as_posix()}"
        return url

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    def validate_runtime_security(self) -> None:
        """Refuse to start in production with a default or weak JWT secret."""
        if self.is_production and (
            len(self.jwt_secret_key.strip()) < 32
            or "CHANGE_ME" in self.jwt_secret_key
            or "insecure" in self.jwt_secret_key.lower()
        ):
            raise RuntimeError(
                "Insecure JWT_SECRET_KEY detected in production. "
                "Set a strong random secret (>= 32 chars) in environment variables."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
