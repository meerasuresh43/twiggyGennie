"""Shared pytest fixtures using an isolated temporary SQLite database."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.database.init_db import init_db
from app.database.seed import seed_database
from app.database.session import build_engine, get_db
from app.main import create_app


@pytest.fixture(scope="session")
def test_db_engine(tmp_path_factory: pytest.TempPathFactory):
    """Create a fresh temporary SQLite DB seeded once from the real v1 dataset."""
    db_path: Path = tmp_path_factory.mktemp("twiggy_test_db") / "test.sqlite3"
    engine = build_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(engine)

    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSessionLocal() as db:
        seed_database(db)

    yield engine, TestingSessionLocal
    engine.dispose()


@pytest.fixture()
def db_session(test_db_engine) -> Generator[Session, None, None]:
    """Provide a database session for direct service/model tests."""
    _engine, TestingSessionLocal = test_db_engine
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client(test_db_engine) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to the isolated seeded test database."""
    _engine, TestingSessionLocal = test_db_engine

    # Disable startup auto-seed against the dev DB during tests
    settings = get_settings()
    orig_auto_seed = settings.auto_seed_on_startup
    settings.auto_seed_on_startup = False

    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        settings.auto_seed_on_startup = orig_auto_seed
