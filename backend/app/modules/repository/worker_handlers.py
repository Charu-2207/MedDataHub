"""INGEST_PROFILE worker handler for Module 1 dataset ingestion."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import DomainError, NotFoundError, RetryableDomainError
from app.core.job_models import ProcessingJob
from app.core.jobs import JobService
from app.core.logging import get_logger
from app.core.storage import StorageService
from app.modules.repository import profiling
from app.modules.repository.models import DatasetVersion

logger = get_logger("meddatahub.repository.worker")


def _get_storage() -> StorageService:
    """Build a storage service from current settings (overridable in integration tests)."""
    return StorageService(get_settings().storage_root)


def handle_ingest_profile(db: Session, job: ProcessingJob) -> tuple[UUID, dict[str, Any]]:
    """Profile one immutable raw version and write its derived Parquet cache."""
    if job.version_id is None:
        raise DomainError(
            "Ingestion job does not reference a dataset version.",
            code="invalid_job_payload",
        )
    version = db.get(DatasetVersion, job.version_id)
    if version is None:
        raise DomainError("Dataset version no longer exists.", code="version_not_found")
    if version.raw_storage_uri is None:
        raise DomainError("Dataset version has no raw artifact.", code="artifact_missing")

    storage = _get_storage()
    try:
        raw_path = storage.verify_integrity(version.raw_storage_uri, version.sha256_checksum)
    except NotFoundError as exc:
        raise RetryableDomainError(
            "Raw artifact is temporarily unavailable for profiling.",
            code="artifact_unavailable",
        ) from exc

    JobService.update_progress(db, job.id, 15)
    try:
        frame = profiling.load_dataframe(
            raw_path, version.file_format, version.sheet_name, version.header_row
        )
    except OSError as exc:
        raise RetryableDomainError(
            "Raw artifact could not be read temporarily.", code="artifact_unreadable"
        ) from exc

    JobService.update_progress(db, job.id, 45)
    profiles = profiling.profile_dataframe(frame)
    JobService.update_progress(db, job.id, 65)
    profiling.persist_profiles(db, version, profiles)

    version.row_count = len(frame)
    version.column_count = len(frame.columns)
    version.parquet_cache_uri = profiling.write_parquet_cache(
        storage, version.dataset_id, version.id, frame
    )
    db.commit()
    JobService.update_progress(db, job.id, 95)

    summary = {
        "version_id": str(version.id),
        "row_count": len(frame),
        "column_count": len(frame.columns),
        "columns_profiled": len(profiles),
        "cache_ready": True,
    }
    logger.info(
        "Dataset version ingestion profiled",
        extra={
            "extra_fields": {
                "dataset_id": str(version.dataset_id),
                "version_id": str(version.id),
                "row_count": len(frame),
                "column_count": len(frame.columns),
            }
        },
    )
    return version.id, summary
