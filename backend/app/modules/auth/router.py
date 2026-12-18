"""Auth API router (/api/v1/auth)."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import ApiResponse, build_meta
from app.core.security import get_current_user
from app.modules.auth.models import User
from app.modules.auth.schemas import LoginRequest, RegisterRequest, TokenResponse, UserRead
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=ApiResponse[UserRead], status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[UserRead]:
    """Register a new researcher account."""
    user = AuthService.register(db, payload)
    return ApiResponse(data=UserRead.model_validate(user), meta=build_meta())


@router.post("/login", response_model=ApiResponse[TokenResponse])
def login_user(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[TokenResponse]:
    """Authenticate credentials and issue a JWT bearer token."""
    token_payload = AuthService.authenticate(db, payload)
    return ApiResponse(data=token_payload, meta=build_meta())


@router.get("/me", response_model=ApiResponse[UserRead])
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> ApiResponse[UserRead]:
    """Return the authenticated user's profile."""
    return ApiResponse(data=UserRead.model_validate(current_user), meta=build_meta())


@router.post("/logout", response_model=ApiResponse[dict[str, str]])
def logout_user(
    _current_user: Annotated[User, Depends(get_current_user)],
) -> ApiResponse[dict[str, str]]:
    """Acknowledge researcher sign-out (client discards stateless JWT)."""
    return ApiResponse(data={"status": "logged_out"}, meta=build_meta())
