"""Authentication helpers (Argon2 + JWT) and dataset-level RBAC/ACL dependencies."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError, NotFoundError, PermissionDeniedError
from app.core.logging import user_id_ctx
from app.modules.auth.models import User
from app.modules.repository.models import Dataset, DatasetPermission, PermissionLevel

password_hasher = PasswordHasher()
bearer_scheme = HTTPBearer(auto_error=False)

PERMISSION_RANK = {
    PermissionLevel.VIEWER.value: 1,
    PermissionLevel.EDITOR.value: 2,
    "owner": 3,
}


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    try:
        return password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def create_access_token(
    user_id: UUID,
    role: str,
    settings: Settings | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    cfg = settings or get_settings()
    expires_delta = timedelta(minutes=cfg.access_token_expire_minutes)
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    token = jwt.encode(payload, cfg.secret_key, algorithm=cfg.jwt_algorithm)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str, settings: Settings | None = None) -> dict:
    """Decode and validate a JWT access token."""
    cfg = settings or get_settings()
    try:
        return jwt.decode(token, cfg.secret_key, algorithms=[cfg.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise DomainError(
            "Invalid or expired authentication token.",
            code="invalid_token",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Resolve and validate the currently authenticated active user."""
    if credentials is None:
        raise DomainError(
            "Authentication credentials were not provided.",
            code="unauthenticated",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    payload = decode_access_token(credentials.credentials)
    raw_sub = payload.get("sub")
    if not raw_sub:
        raise DomainError(
            "Token subject is missing.",
            code="invalid_token",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user = db.get(User, UUID(raw_sub))
    if user is None or not user.is_active:
        raise DomainError(
            "User account not found or inactive.",
            code="unauthenticated",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user_id_ctx.set(str(user.id))
    return user


def resolve_dataset_access(
    db: Session,
    dataset_id: UUID,
    user: User,
    required_level: str = PermissionLevel.VIEWER.value,
) -> tuple[Dataset, str]:
    """Verify dataset existence and check owner/editor/viewer permission."""
    dataset = db.get(Dataset, dataset_id)
    if dataset is None or dataset.is_archived:
        raise NotFoundError("Dataset not found.", code="dataset_not_found")

    effective_role: str | None = None
    if dataset.owner_id == user.id or user.role == "admin":
        effective_role = "owner"
    else:
        perm = db.scalar(
            select(DatasetPermission).where(
                DatasetPermission.dataset_id == dataset_id,
                DatasetPermission.user_id == user.id,
            )
        )
        if perm is not None:
            effective_role = perm.permission

    if effective_role is None:
        raise PermissionDeniedError("You do not have access to this dataset.")

    if PERMISSION_RANK[effective_role] < PERMISSION_RANK[required_level]:
        raise PermissionDeniedError(
            f"Operation requires '{required_level}' permission on this dataset."
        )

    return dataset, effective_role
