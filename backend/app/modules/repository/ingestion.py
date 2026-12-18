"""Secure CSV/Excel ingestion: inspection, immutable raw writes, and transactional staging."""

import csv
import io
import uuid
from itertools import islice
from pathlib import Path
from typing import BinaryIO

from fastapi import UploadFile
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError as SqlAlchemyIntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.exceptions import DomainError, ResourceLimitError, ValidationError
from app.core.job_models import JobType, ProcessingJob
from app.core.jobs import JobService
from app.core.logging import get_logger
from app.core.storage import StorageService
from app.modules.auth.models import User
from app.modules.repository.models import Dataset, DatasetVersion, OriginType, PermissionLevel
from app.modules.repository.schemas import (
    DatasetCreate,
    UploadAcceptedRead,
    UploadInspectionRead,
)
from app.modules.repository.service import RepositoryService

logger = get_logger("meddatahub.repository.ingestion")

ALLOWED_EXTENSIONS = {"csv": "csv", "xlsx": "xlsx", "xls": "xls"}
MAX_COLUMNS = 1000
MAX_HEADER_ROW = 1000
CSV_SAMPLE_BYTES = 2 * 1024 * 1024


def detect_format(filename: str | None) -> str:
    """Map a sanitized upload filename to a supported, non-executable file format."""
    safe_name = Path((filename or "").replace("\\", "/")).name
    extension = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    if extension not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            "Only .csv, .xlsx, and .xls uploads are supported.",
            code="unsupported_file_format",
        )
    return ALLOWED_EXTENSIONS[extension]


def safe_original_filename(filename: str | None) -> str:
    """Strip any directory components and enforce the database column length."""
    name = Path((filename or "").replace("\\", "/")).name
    return (name or "upload")[0:255]


def _read_bounded(stream: BinaryIO, max_bytes: int) -> bytes:
    stream.seek(0)
    data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ResourceLimitError(
            f"Uploaded file exceeds the configured limit of {max_bytes} bytes.",
            code="upload_size_exceeded",
        )
    stream.seek(0)
    return data


def _validate_headers(headers: list[str]) -> list[str]:
    if not headers or not any(value.strip() for value in headers):
        raise ValidationError("The selected header row is empty.", code="empty_header")
    if len(headers) > MAX_COLUMNS:
        raise ResourceLimitError(
            f"Datasets with more than {MAX_COLUMNS} columns are not supported.",
            code="column_limit_exceeded",
        )
    return headers


def _csv_headers(sample: bytes, header_row: int) -> list[str]:
    try:
        text = sample.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("CSV uploads must be UTF-8 encoded.", code="invalid_encoding") from exc

    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel

    rows = list(islice(csv.reader(io.StringIO(text), dialect), header_row + 1))
    if not rows:
        raise ValidationError("The selected header row is missing.", code="missing_header")
    return _validate_headers([str(value).strip() for value in rows[-1]])


def _excel_headers(
    source: BinaryIO | Path,
    sheet_name: str | None,
    header_row: int,
) -> tuple[list[str], list[str]]:
    try:
        workbook = load_workbook(source, read_only=True, data_only=True)
    except Exception as exc:
        raise ValidationError("Excel workbook could not be read.", code="invalid_workbook") from exc
    try:
        sheets = list(workbook.sheetnames)
        if not sheets:
            raise ValidationError("Excel workbook contains no sheets.", code="empty_workbook")
        selected = sheet_name or sheets[0]
        if selected not in sheets:
            raise ValidationError("Selected Excel sheet was not found.", code="sheet_not_found")
        worksheet = workbook[selected]
        header_values = next(
            worksheet.iter_rows(min_row=header_row + 1, max_row=header_row + 1, values_only=True),
            None,
        )
        headers = (
            ["" if value is None else str(value).strip() for value in header_values]
            if header_values is not None
            else []
        )
        while headers and not headers[-1]:
            headers.pop()
        return sheets, _validate_headers(headers)
    finally:
        workbook.close()


def inspect_upload(
    upload: UploadFile,
    settings: Settings,
    *,
    sheet_name: str | None = None,
    header_row: int = 0,
) -> UploadInspectionRead:
    """Inspect file structure only; never return or log cell values."""
    if not 0 <= header_row <= MAX_HEADER_ROW:
        raise ValidationError("Header row is out of range.", code="invalid_header_row")
    file_format = detect_format(upload.filename)
    data = _read_bounded(upload.file, settings.max_upload_size_bytes)

    sheets: list[str] = []
    selected: str | None = None
    if file_format == "csv":
        headers = _csv_headers(data[:CSV_SAMPLE_BYTES], header_row)
    else:
        sheets, headers = _excel_headers(io.BytesIO(data), sheet_name, header_row)
        selected = sheet_name or sheets[0]

    return UploadInspectionRead(
        file_format=file_format,
        sheet_names=sheets,
        default_sheet=sheets[0] if sheets else None,
        sheet_name=selected,
        header_row=header_row,
        headers=headers,
        column_count=len(headers),
    )


def validate_stored_artifact(
    path: Path,
    file_format: str,
    sheet_name: str | None,
    header_row: int,
) -> int:
    """Reject unparseable uploads before any database state is committed."""
    if not 0 <= header_row <= MAX_HEADER_ROW:
        raise ValidationError("Header row is out of range.", code="invalid_header_row")
    if file_format == "csv":
        with path.open("rb") as handle:
            return len(_csv_headers(handle.read(CSV_SAMPLE_BYTES), header_row))
    _sheets, headers = _excel_headers(path, sheet_name, header_row)
    return len(headers)


class IngestionService:
    """Stage immutable raw uploads, versions, and their ingestion jobs atomically."""

    @staticmethod
    def stage_upload(
        db: Session,
        storage: StorageService,
        user: User,
        upload: UploadFile,
        settings: Settings,
        *,
        metadata: DatasetCreate | None = None,
        dataset_id: uuid.UUID | None = None,
        sheet_name: str | None = None,
        header_row: int = 0,
    ) -> tuple[Dataset, DatasetVersion, ProcessingJob]:
        """Persist a dataset/version/job or fully roll back database and storage state."""
        file_format = detect_format(upload.filename)
        original_filename = safe_original_filename(upload.filename)
        if not 0 <= header_row <= MAX_HEADER_ROW:
            raise ValidationError("Header row is out of range.", code="invalid_header_row")

        raw_uri: str | None = None
        try:
            if dataset_id is not None:
                dataset, _role = RepositoryService.get_dataset(
                    db, user, dataset_id, PermissionLevel.EDITOR.value
                )
                highest = db.scalar(
                    select(func.max(DatasetVersion.version_number)).where(
                        DatasetVersion.dataset_id == dataset.id
                    )
                )
                next_number = (highest or 0) + 1
            else:
                if metadata is None:
                    raise ValidationError("Dataset metadata is required for a new upload.")
                dataset = RepositoryService.create_dataset(db, user, metadata, commit=False)
                next_number = 1

            version = DatasetVersion(
                dataset_id=dataset.id,
                parent_version_id=None,
                version_number=next_number,
                version_tag=f"v{next_number}-raw",
                origin_type=OriginType.RAW_UPLOAD.value,
                original_filename=original_filename,
                file_format=file_format,
                sheet_name=sheet_name if file_format != "csv" else None,
                header_row=header_row,
                sha256_checksum="",
                file_size_bytes=0,
                created_by=user.id,
            )
            db.add(version)
            db.flush()

            raw_uri, checksum, size_bytes = storage.write_raw_once(
                dataset_id=dataset.id,
                version_id=version.id,
                extension=file_format,
                stream=upload.file,
                max_bytes=settings.max_upload_size_bytes,
            )
            column_count = validate_stored_artifact(
                storage.resolve_uri(raw_uri), file_format, sheet_name, header_row
            )

            version.raw_storage_uri = raw_uri
            version.sha256_checksum = checksum
            version.file_size_bytes = size_bytes
            version.column_count = column_count
            dataset.latest_version_id = version.id

            job = JobService.enqueue(
                db,
                job_type=JobType.INGEST_PROFILE.value,
                created_by=user.id,
                dataset_id=dataset.id,
                version_id=version.id,
                payload={"sheet_name": sheet_name, "header_row": header_row},
                max_retries=1,
                commit=False,
            )
            db.commit()
            db.refresh(dataset)
            db.refresh(version)
            db.refresh(job)
        except SqlAlchemyIntegrityError as exc:
            db.rollback()
            if raw_uri is not None:
                storage.discard_raw(raw_uri)
            raise DomainError(
                "Upload could not be persisted due to a database conflict.",
                code="upload_persistence_error",
            ) from exc
        except Exception:
            db.rollback()
            if raw_uri is not None:
                storage.discard_raw(raw_uri)
            raise

        logger.info(
            "Raw dataset version staged",
            extra={
                "extra_fields": {
                    "dataset_id": str(dataset.id),
                    "version_id": str(version.id),
                    "job_id": str(job.id),
                    "file_format": file_format,
                }
            },
        )
        return dataset, version, job

    @staticmethod
    def accepted_response(
        dataset: Dataset,
        version: DatasetVersion,
        job,
    ) -> UploadAcceptedRead:
        """Build the asynchronous upload acceptance response."""
        return UploadAcceptedRead(
            dataset_id=dataset.id,
            version_id=version.id,
            job_id=job.id,
            status="queued",
            message=(
                f"Version {version.version_tag} staged; "
                "poll the job endpoint for profiling status."
            ),
        )
