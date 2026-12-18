"""Phase 0 tests for authentication, JWT handling, and dataset-level permissions."""

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import DomainError, PermissionDeniedError
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    resolve_dataset_access,
    verify_password,
)
from app.main import create_app
from app.modules.auth.models import User, UserRole
from app.modules.repository.models import Dataset, DatasetPermission, PermissionLevel


def test_argon2_password_hashing_and_verification() -> None:
    hashed = hash_password("StrongMedPass123!")
    assert hashed != "StrongMedPass123!"
    assert verify_password("StrongMedPass123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_jwt_create_and_decode_roundtrip() -> None:
    uid = uuid.uuid4()
    token, expires_in = create_access_token(uid, UserRole.RESEARCHER.value)
    assert expires_in > 0
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["role"] == UserRole.RESEARCHER.value


def test_jwt_rejects_tampered_token() -> None:
    uid = uuid.uuid4()
    token, _ = create_access_token(uid, UserRole.RESEARCHER.value)
    with pytest.raises(DomainError) as exc_info:
        decode_access_token(token + "tamper")
    assert exc_info.value.status_code == 401


def test_health_endpoint_returns_envelope_with_request_id() -> None:
    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["error"] is None
    assert "request_id" in body["meta"]
    assert resp.headers.get("X-Request-ID") == body["meta"]["request_id"]
    assert body["data"]["status"] in {"ok", "degraded"}


def test_dataset_acl_enforces_viewer_vs_editor_without_db() -> None:
    owner_id = uuid.uuid4()
    viewer_id = uuid.uuid4()
    stranger_id = uuid.uuid4()
    dataset_id = uuid.uuid4()

    dataset = Dataset(id=dataset_id, owner_id=owner_id, title="Cardio Cohort", medical_domain="cardiology")
    viewer_user = User(id=viewer_id, email="viewer@med.org", password_hash="x", full_name="Viewer", role="researcher")
    stranger_user = User(id=stranger_id, email="stranger@med.org", password_hash="x", full_name="Stranger", role="researcher")

    mock_db = MagicMock(spec=Session)
    mock_db.get.return_value = dataset

    # Viewer has viewer access
    mock_db.scalar.return_value = DatasetPermission(
        dataset_id=dataset_id,
        user_id=viewer_id,
        permission=PermissionLevel.VIEWER.value,
        granted_by=owner_id,
    )
    _, role = resolve_dataset_access(mock_db, dataset_id, viewer_user, PermissionLevel.VIEWER.value)
    assert role == PermissionLevel.VIEWER.value

    # Viewer is denied editor access
    with pytest.raises(PermissionDeniedError):
        resolve_dataset_access(mock_db, dataset_id, viewer_user, PermissionLevel.EDITOR.value)

    # Stranger with no permission row is denied
    mock_db.scalar.return_value = None
    with pytest.raises(PermissionDeniedError):
        resolve_dataset_access(mock_db, dataset_id, stranger_user, PermissionLevel.VIEWER.value)


def test_register_login_and_me_mysql(api_client: TestClient) -> None:
    reg_resp = api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "researcher@example.edu",
            "password": "SecurePassword123!",
            "full_name": "Dr. Asha Rao",
            "institution": "Med Research Lab",
        },
    )
    assert reg_resp.status_code == 201
    assert reg_resp.json()["data"]["email"] == "researcher@example.edu"

    dup_resp = api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "researcher@example.edu",
            "password": "SecurePassword123!",
            "full_name": "Duplicate User",
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "email_exists"

    login_resp = api_client.post(
        "/api/v1/auth/login",
        json={"email": "researcher@example.edu", "password": "SecurePassword123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["data"]["access_token"]

    me_resp = api_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["data"]["full_name"] == "Dr. Asha Rao"
