"""Auth domain service handling registration and credential verification."""

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import DomainError, IntegrityError
from app.core.logging import get_logger
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.auth.models import User, UserRole
from app.modules.auth.schemas import LoginRequest, RegisterRequest, TokenResponse, UserRead

logger = get_logger("meddatahub.auth")


class AuthService:
    """User registration and authentication operations."""

    @staticmethod
    def register(db: Session, payload: RegisterRequest) -> User:
        normalized_email = payload.email.strip().lower()
        existing = db.scalar(select(User).where(User.email == normalized_email))
        if existing is not None:
            raise IntegrityError("An account with this email already exists.", code="email_exists")

        user = User(
            email=normalized_email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            institution=payload.institution.strip() if payload.institution else None,
            role=UserRole.RESEARCHER.value,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        logger.info("Registered new researcher account", extra={"extra_fields": {"new_user_id": str(user.id)}})
        return user

    @staticmethod
    def authenticate(db: Session, payload: LoginRequest) -> TokenResponse:
        normalized_email = payload.email.strip().lower()
        user = db.scalar(select(User).where(User.email == normalized_email))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise DomainError(
                "Invalid email or password.",
                code="invalid_credentials",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_active:
            raise DomainError(
                "User account is deactivated.",
                code="inactive_account",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        token, expires_in = create_access_token(user.id, user.role)
        return TokenResponse(
            access_token=token,
            expires_in=expires_in,
            user=UserRead.model_validate(user),
        )
