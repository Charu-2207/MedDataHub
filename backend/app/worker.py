"""Standalone MySQL-backed background worker entrypoint (`python -m app.worker`)."""

import os
import signal
import socket
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings

# Register every ORM model on the shared Base metadata before sessions flush/commit.
# FastAPI receives this through its router imports; the standalone worker needs it explicitly.
from app.core import models_registry  # noqa: F401
from app.core.database import SessionLocal
from app.core.exceptions import DomainError, RetryableDomainError
from app.core.job_models import ProcessingJob
from app.core.jobs import JobService
from app.core.logging import configure_logging, get_logger, job_id_ctx
from app.modules.repository import register_worker_handlers

JobHandler = Callable[[Session, ProcessingJob], tuple[Any, dict[str, Any] | None]]

logger = get_logger("meddatahub.worker")
_JOB_HANDLERS: dict[str, JobHandler] = {}
_SHUTDOWN_REQUESTED = False


def register_handler(job_type: str, handler: JobHandler) -> None:
    """Register an execution handler for a specific ProcessingJob.job_type."""
    _JOB_HANDLERS[job_type] = handler


def process_single_job(db: Session, job: ProcessingJob) -> None:
    """Execute one claimed ProcessingJob with structured error capture."""
    token = job_id_ctx.set(str(job.id))
    try:
        handler = _JOB_HANDLERS.get(job.job_type)
        if handler is None:
            JobService.mark_failed(
                db,
                job.id,
                error_code="unregistered_job_type",
                error_message=f"No worker handler registered for job type '{job.job_type}'.",
            )
            return

        logger.info("Executing job", extra={"extra_fields": {"job_type": job.job_type}})
        result_entity_id, result_summary = handler(db, job)
        JobService.mark_completed(
            db,
            job.id,
            result_entity_id=result_entity_id,
            result_summary=result_summary,
        )
        logger.info("Job completed", extra={"extra_fields": {"job_type": job.job_type}})
    except DomainError as exc:
        retryable = isinstance(exc, RetryableDomainError)
        logger.warning(
            "Job failed with domain error",
            extra={
                "extra_fields": {
                    "job_type": job.job_type,
                    "error_code": exc.code,
                    "retryable": retryable,
                }
            },
        )
        JobService.mark_failed(
            db,
            job.id,
            error_code=exc.code,
            error_message=exc.message,
            allow_retry=retryable,
        )
    except Exception:
        logger.exception("Job crashed unexpectedly", extra={"extra_fields": {"job_type": job.job_type}})
        JobService.mark_failed(
            db,
            job.id,
            error_code="worker_execution_error",
            error_message="Background task failed due to an unexpected internal error.",
        )
    finally:
        job_id_ctx.reset(token)


def _handle_signal(_signum: int, _frame: Any) -> None:
    global _SHUTDOWN_REQUESTED
    _SHUTDOWN_REQUESTED = True
    logger.info("Shutdown signal received; finishing current job if any.")


def run_worker_loop() -> None:
    """Run the polling worker loop until SIGINT/SIGTERM."""
    settings = get_settings()
    configure_logging(settings.log_level)
    register_worker_handlers(register_handler)
    worker_id = f"{socket.gethostname()}:{os.getpid()}"

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    logger.info("MedDataHub worker started", extra={"extra_fields": {"worker_id": worker_id}})

    # Recover stale jobs from prior crashes on startup.
    with SessionLocal() as db:
        recovered = JobService.fail_stale_jobs(db, settings.worker_job_lease_seconds)
        if recovered:
            logger.warning("Marked stale running jobs as failed", extra={"extra_fields": {"count": recovered}})

    while not _SHUTDOWN_REQUESTED:
        with SessionLocal() as db:
            job = JobService.claim_next_job(db, worker_id=worker_id)
            if job is not None:
                process_single_job(db, job)
                continue

        time.sleep(settings.worker_poll_interval_seconds)

    logger.info("MedDataHub worker stopped cleanly.")


if __name__ == "__main__":
    run_worker_loop()
