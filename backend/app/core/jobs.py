"""MySQL 8.0.43 InnoDB background job queue service using FOR UPDATE SKIP LOCKED."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.job_models import JobStatus, ProcessingJob


class JobService:
    """Manages queueing, atomic claiming, progress, retries, and stale-job recovery."""

    @staticmethod
    def enqueue(
        db: Session,
        *,
        job_type: str,
        created_by: UUID,
        payload: dict[str, Any] | None = None,
        dataset_id: UUID | None = None,
        version_id: UUID | None = None,
        max_retries: int = 0,
        commit: bool = True,
    ) -> ProcessingJob:
        """Create a queued background job, optionally deferring commit to the caller."""
        job = ProcessingJob(
            job_type=job_type,
            status=JobStatus.QUEUED.value,
            progress_pct=0,
            retry_count=0,
            max_retries=max_retries,
            dataset_id=dataset_id,
            version_id=version_id,
            payload=payload or {},
            created_by=created_by,
        )
        db.add(job)
        if commit:
            db.commit()
            db.refresh(job)
        else:
            db.flush()
        return job

    @staticmethod
    def claim_next_job(db: Session, worker_id: str) -> ProcessingJob | None:
        """Atomically claim the oldest queued job using MySQL InnoDB SKIP LOCKED."""
        stmt = (
            select(ProcessingJob)
            .where(ProcessingJob.status == JobStatus.QUEUED.value)
            .order_by(ProcessingJob.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        job = db.scalar(stmt)
        if job is None:
            db.rollback()
            return None

        now = datetime.now(UTC)
        job.status = JobStatus.RUNNING.value
        job.worker_id = worker_id
        job.started_at = now
        job.heartbeat_at = now
        job.progress_pct = 5
        db.commit()
        db.refresh(job)
        return job

    @staticmethod
    def update_progress(db: Session, job_id: UUID, progress_pct: int) -> None:
        """Update job completion percentage and refresh worker heartbeat."""
        clamped = max(0, min(100, progress_pct))
        db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(progress_pct=clamped, heartbeat_at=datetime.now(UTC))
        )
        db.commit()

    @staticmethod
    def mark_completed(
        db: Session,
        job_id: UUID,
        *,
        result_entity_id: UUID | None = None,
        result_summary: dict[str, Any] | None = None,
    ) -> None:
        """Mark a running job as completed."""
        now = datetime.now(UTC)
        db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(
                status=JobStatus.COMPLETED.value,
                progress_pct=100,
                result_entity_id=result_entity_id,
                result_summary=result_summary,
                heartbeat_at=now,
                completed_at=now,
            )
        )
        db.commit()

    @staticmethod
    def mark_failed(
        db: Session,
        job_id: UUID,
        *,
        error_code: str,
        error_message: str,
        allow_retry: bool = False,
    ) -> None:
        """Mark a running job as failed, or re-queue if transient retries remain."""
        now = datetime.now(UTC)
        job = db.get(ProcessingJob, job_id)
        if job is None:
            return

        if allow_retry and job.retry_count < job.max_retries:
            job.status = JobStatus.QUEUED.value
            job.retry_count += 1
            job.worker_id = None
            job.heartbeat_at = None
            job.error_code = error_code
            job.error_message = error_message
        else:
            job.status = JobStatus.FAILED.value
            job.error_code = error_code
            job.error_message = error_message
            job.heartbeat_at = now
            job.completed_at = now
        db.commit()

    @staticmethod
    def fail_stale_jobs(db: Session, lease_seconds: int) -> int:
        """Recover jobs stuck in RUNNING state past their worker heartbeat lease."""
        cutoff = datetime.now(UTC) - timedelta(seconds=lease_seconds)
        now = datetime.now(UTC)
        stale_jobs = db.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.status == JobStatus.RUNNING.value,
                ProcessingJob.heartbeat_at < cutoff,
            )
            .with_for_update(skip_locked=True)
        ).all()

        recovered = 0
        for job in stale_jobs:
            recovered += 1
            if job.retry_count < job.max_retries:
                job.status = JobStatus.QUEUED.value
                job.retry_count += 1
                job.worker_id = None
                job.heartbeat_at = None
                job.error_code = "worker_lease_expired_requeued"
                job.error_message = "Worker lease expired; job re-queued for retry."
            else:
                job.status = JobStatus.FAILED.value
                job.error_code = "worker_lease_expired"
                job.error_message = "Worker heartbeat expired before job completion."
                job.completed_at = now

        db.commit()
        return recovered
