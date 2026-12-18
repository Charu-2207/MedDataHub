"""Shared Pytest fixtures for MedDataHub unit and MySQL 8.0.43 integration tests."""

import uuid
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.core import models_registry  # noqa: F401
from app.core.database import Base, create_db_engine, get_db
from app.core.storage import StorageService
from app.main import create_app
from app.modules.repository.router import get_storage


@pytest.fixture
def tmp_storage(tmp_path: Path) -> StorageService:
    """Isolated temporary StorageService directory."""
    return StorageService(tmp_path / "storage")


@pytest.fixture
def mysql_engine() -> Generator[Engine, None, None]:
    """Provide an isolated MySQL engine pointing strictly to meddatahub_test."""
    settings = get_settings()
    dev_url = make_url(settings.database_url)
    test_url = make_url(settings.test_database_url)

    if test_url.database != "meddatahub_test" or test_url.database == dev_url.database:
        pytest.fail(
            "TEST_DATABASE_URL must target the separate 'meddatahub_test' database "
            "and never match DATABASE_URL."
        )

    if "DB_USER" in (test_url.username or "") or "DB_PASSWORD" in (test_url.password or ""):
        pytest.skip("MySQL test credentials are not configured in environment/.env.")

    engine = create_db_engine(settings.test_database_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        engine.dispose()
        pytest.skip(f"MySQL test database unavailable (meddatahub_test): {type(exc).__name__}")

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def db_session(mysql_engine: Engine) -> Generator[Session, None, None]:
    """Yield a clean SQLAlchemy session bound to meddatahub_test."""
    TestingSessionLocal = sessionmaker(
        bind=mysql_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by the isolated MySQL test session."""
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client


@pytest.fixture
def upload_client(db_session: Session, tmp_storage: StorageService) -> Generator[TestClient, None, None]:
    """TestClient using an isolated temporary storage root for upload workflows."""
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = lambda: tmp_storage
    with TestClient(app) as client:
        yield client


@pytest.fixture
def registered_user(upload_client: TestClient):
    """Register and authenticate one researcher; return (email, auth headers, user id)."""
    email = f"researcher_{uuid.uuid4().hex[:10]}@example.edu"
    response = upload_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Repository Test Researcher",
            "institution": "MedDataHub Test Lab",
        },
    )
    assert response.status_code == 201, response.text
    login = upload_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["data"]["access_token"]
    return email, {"Authorization": f"Bearer {token}"}, login.json()["data"]["user"]["id"]


@pytest.fixture
def second_user(upload_client: TestClient):
    """Register and authenticate a second researcher for ACL isolation tests."""
    email = f"peer_{uuid.uuid4().hex[:10]}@example.edu"
    response = upload_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Repository Peer Researcher",
        },
    )
    assert response.status_code == 201, response.text
    login = upload_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["data"]["access_token"]
    return email, {"Authorization": f"Bearer {token}"}, login.json()["data"]["user"]["id"]
