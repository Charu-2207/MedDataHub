"""FastAPI modular monolith entrypoint for MedDataHub."""

import uuid
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.core.exceptions import ApiResponse, build_meta, register_exception_handlers
from app.core.jobs_router import router as jobs_router
from app.core.logging import configure_logging, get_logger, request_id_ctx, user_id_ctx
from app.core.storage import StorageService
from app.modules.ai_readiness.router import router as ai_readiness_router
from app.modules.auth.router import router as auth_router
from app.modules.etl.router import router as etl_router
from app.modules.population.router import router as population_router
from app.modules.quality.router import router as quality_router
from app.modules.reports.router import router as reports_router
from app.modules.repository.router import router as repository_router
from app.modules.synthmed.router import router as synthmed_router

logger = get_logger("meddatahub.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    app.state.storage = StorageService(settings.storage_root)
    logger.info("MedDataHub API initialized", extra={"extra_fields": {"env": settings.environment}})
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="AI-Ready Medical Dataset Repository and Synthetic Data Generation Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_context(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        req_token = request_id_ctx.set(req_id)
        usr_token = user_id_ctx.set(None)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_ctx.reset(req_token)
            user_id_ctx.reset(usr_token)

    register_exception_handlers(app)

    @app.get(f"{settings.api_v1_prefix}/health", tags=["System"])
    def health_check(db: Annotated[Session, Depends(get_db)]) -> ApiResponse[dict[str, str]]:
        """Verify API liveness and MySQL 8.0.43 database connectivity."""
        db_status = "connected"
        try:
            db.execute(text("SELECT 1"))
        except SQLAlchemyError:
            db_status = "unavailable"
        overall = "ok" if db_status == "connected" else "degraded"
        return ApiResponse(
            data={"status": overall, "database": db_status},
            meta=build_meta(),
        )

    for module_router in (
        auth_router,
        repository_router,
        etl_router,
        quality_router,
        population_router,
        ai_readiness_router,
        synthmed_router,
        reports_router,
        jobs_router,
    ):
        app.include_router(module_router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
