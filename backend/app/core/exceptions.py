"""Domain exception hierarchy, clinical disclaimer, and uniform API envelope."""

from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.core.logging import get_logger, request_id_ctx

T = TypeVar("T")
logger = get_logger("meddatahub.exceptions")

CLINICAL_VALIDITY_DISCLAIMER = (
    "Automated checks in MedDataHub evaluate technical and statistical data properties only. "
    "They do not establish clinical validity, diagnostic accuracy, or regulatory suitability "
    "without domain-expert review."
)


class ApiError(BaseModel):
    code: str
    message: str
    details: Any = None


class ApiResponse(BaseModel, Generic[T]):
    """Consistent response envelope across all MedDataHub endpoints."""

    data: T | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    error: ApiError | None = None


def build_meta(**extra: Any) -> dict[str, Any]:
    """Build standard metadata block containing request_id and UTC timestamp."""
    meta: dict[str, Any] = {
        "request_id": request_id_ctx.get(),
        "timestamp": datetime.now(UTC).isoformat(),
    }
    meta.update(extra)
    return meta


class DomainError(Exception):
    """Base exception for expected domain or validation failures."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    default_code: str = "domain_error"

    def __init__(
        self,
        message: str,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class ValidationError(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    default_code = "validation_error"


class PermissionDeniedError(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "permission_denied"


class NotFoundError(DomainError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "not_found"


class RetryableDomainError(DomainError):
    """Expected transient failure that the worker may re-queue up to max_retries."""

    retryable = True


class ResourceLimitError(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    default_code = "resource_limit_exceeded"


class IntegrityError(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "integrity_error"


def register_exception_handlers(app: FastAPI) -> None:
    """Attach uniform JSON error handlers to the FastAPI application."""

    @app.exception_handler(DomainError)
    async def handle_domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        payload = ApiResponse(
            data=None,
            meta=build_meta(),
            error=ApiError(code=exc.code, message=exc.message, details=exc.details),
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        payload = ApiResponse(
            data=None,
            meta=build_meta(),
            error=ApiError(
                code="request_validation_error",
                message="Request validation failed.",
                details=exc.errors(),
            ),
        )
        return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content=payload.model_dump())

    @app.exception_handler(HTTPException)
    async def handle_http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        payload = ApiResponse(
            data=None,
            meta=build_meta(),
            error=ApiError(code="http_error", message=str(exc.detail)),
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception", extra={"extra_fields": {"error_type": type(exc).__name__}})
        payload = ApiResponse(
            data=None,
            meta=build_meta(),
            error=ApiError(code="internal_server_error", message="An unexpected internal error occurred."),
        )
        return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content=payload.model_dump())
