"""Module 1 (Dataset Repository) API router."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import ApiResponse, ValidationError, build_meta
from app.core.security import get_current_user
from app.core.storage import StorageService
from app.modules.auth.models import User
from app.modules.repository import profiling
from app.modules.repository.ingestion import IngestionService, inspect_upload
from app.modules.repository.schemas import (
    ColumnProfileRead,
    ColumnRoleUpdateRequest,
    DatasetCreate,
    DatasetMetadataUpdate,
    DatasetPermissionRead,
    DatasetRead,
    DatasetVersionRead,
    PermissionGrantRequest,
    PermissionUpdateRequest,
    PreviewRead,
    UploadAcceptedRead,
    UploadInspectionRead,
)
from app.modules.repository.service import RepositoryService

router = APIRouter(prefix="/datasets", tags=["1. Dataset Repository"])


def get_storage(request: Request) -> StorageService:
    """Return the process-wide storage service configured at application startup."""
    return request.app.state.storage


def _parse_metadata(metadata_json: str) -> DatasetCreate:
    try:
        return DatasetCreate.model_validate_json(metadata_json)
    except PydanticValidationError as exc:
        raise ValidationError("Dataset metadata is invalid.", code="invalid_metadata") from exc


@router.post("/uploads/inspect", response_model=ApiResponse[UploadInspectionRead])
def inspect_upload_endpoint(
    file: UploadFile,
    current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    sheet_name: Annotated[str | None, Form()] = None,
    header_row: Annotated[int, Form(ge=0, le=1000)] = 0,
) -> ApiResponse[UploadInspectionRead]:
    """Return sheet names and headers only; cell values are never read or logged."""
    result = inspect_upload(
        file, settings, sheet_name=sheet_name or None, header_row=header_row
    )
    return ApiResponse(data=result, meta=build_meta())


@router.post(
    "/uploads",
    response_model=ApiResponse[UploadAcceptedRead],
    status_code=status.HTTP_202_ACCEPTED,
)
def upload_dataset(
    file: UploadFile,
    metadata_json: Annotated[str, Form(min_length=2)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageService, Depends(get_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
    sheet_name: Annotated[str | None, Form()] = None,
    header_row: Annotated[int, Form(ge=0, le=1000)] = 0,
) -> ApiResponse[UploadAcceptedRead]:
    """Stage a new dataset and immutable raw version, then queue profiling."""
    dataset, version, job = IngestionService.stage_upload(
        db,
        storage,
        current_user,
        file,
        settings,
        metadata=_parse_metadata(metadata_json),
        sheet_name=sheet_name or None,
        header_row=header_row,
    )
    return ApiResponse(
        data=IngestionService.accepted_response(dataset, version, job),
        meta=build_meta(),
    )


@router.post(
    "/{dataset_id}/versions",
    response_model=ApiResponse[UploadAcceptedRead],
    status_code=status.HTTP_202_ACCEPTED,
)
def upload_dataset_version(
    dataset_id: UUID,
    file: UploadFile,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageService, Depends(get_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
    sheet_name: Annotated[str | None, Form()] = None,
    header_row: Annotated[int, Form(ge=0, le=1000)] = 0,
) -> ApiResponse[UploadAcceptedRead]:
    """Add a new immutable raw version to an existing dataset (editor permission required)."""
    dataset, version, job = IngestionService.stage_upload(
        db,
        storage,
        current_user,
        file,
        settings,
        dataset_id=dataset_id,
        sheet_name=sheet_name or None,
        header_row=header_row,
    )
    return ApiResponse(
        data=IngestionService.accepted_response(dataset, version, job),
        meta=build_meta(),
    )


@router.post("", response_model=ApiResponse[DatasetRead], status_code=status.HTTP_201_CREATED)
def create_dataset(
    payload: DatasetCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetRead]:
    """Create a logical dataset container with user-provided metadata."""
    dataset = RepositoryService.create_dataset(db, current_user, payload)
    return ApiResponse(
        data=RepositoryService.to_read(dataset, "owner", 0),
        meta=build_meta(),
    )


@router.get("", response_model=ApiResponse[list[DatasetRead]])
def list_datasets(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=200),
    medical_domain: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ApiResponse[list[DatasetRead]]:
    """List datasets visible to the caller (owned or explicitly shared)."""
    items, total = RepositoryService.list_datasets(
        db,
        current_user,
        include_archived=include_archived,
        search=search,
        medical_domain=medical_domain,
        limit=limit,
        offset=offset,
    )
    return ApiResponse(data=items, meta=build_meta(total=total, limit=limit, offset=offset))


@router.get("/{dataset_id}", response_model=ApiResponse[DatasetRead])
def get_dataset(
    dataset_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetRead]:
    """Return one dataset after ACL enforcement."""
    dataset, role = RepositoryService.get_dataset(db, current_user, dataset_id)
    count = len(dataset.versions)
    return ApiResponse(
        data=RepositoryService.to_read(dataset, role, count),
        meta=build_meta(),
    )


@router.patch("/{dataset_id}", response_model=ApiResponse[DatasetRead])
def update_dataset_metadata(
    dataset_id: UUID,
    payload: DatasetMetadataUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetRead]:
    """Update descriptive metadata only; source data and schema are never modified."""
    dataset = RepositoryService.update_metadata(db, current_user, dataset_id, payload)
    role = RepositoryService.effective_role(db, dataset, current_user)
    return ApiResponse(
        data=RepositoryService.to_read(dataset, role, len(dataset.versions)),
        meta=build_meta(),
    )


@router.post("/{dataset_id}/archive", response_model=ApiResponse[DatasetRead])
def archive_dataset(
    dataset_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetRead]:
    """Soft-archive a dataset; all versions and ACL entries remain intact."""
    dataset = RepositoryService.set_archived(db, current_user, dataset_id, archived=True)
    return ApiResponse(
        data=RepositoryService.to_read(dataset, "owner", len(dataset.versions)),
        meta=build_meta(),
    )


@router.post("/{dataset_id}/unarchive", response_model=ApiResponse[DatasetRead])
def unarchive_dataset(
    dataset_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetRead]:
    """Restore an archived dataset without recreating or deleting any rows."""
    dataset = RepositoryService.set_archived(db, current_user, dataset_id, archived=False)
    return ApiResponse(
        data=RepositoryService.to_read(dataset, "owner", len(dataset.versions)),
        meta=build_meta(),
    )


@router.get("/{dataset_id}/versions", response_model=ApiResponse[list[DatasetVersionRead]])
def list_versions(
    dataset_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[list[DatasetVersionRead]]:
    """Return the immutable version history, newest first."""
    versions = RepositoryService.list_versions(db, current_user, dataset_id)
    return ApiResponse(
        data=[DatasetVersionRead.model_validate(version) for version in versions],
        meta=build_meta(),
    )


@router.get("/{dataset_id}/versions/{version_id}", response_model=ApiResponse[DatasetVersionRead])
def get_version(
    dataset_id: UUID,
    version_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetVersionRead]:
    """Return metadata for one immutable version."""
    version = RepositoryService.get_version(db, current_user, dataset_id, version_id)
    return ApiResponse(data=DatasetVersionRead.model_validate(version), meta=build_meta())


@router.get(
    "/{dataset_id}/versions/{version_id}/preview",
    response_model=ApiResponse[PreviewRead],
)
def preview_version(
    dataset_id: UUID,
    version_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageService, Depends(get_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int | None, Query(ge=1, le=1000)] = None,
) -> ApiResponse[PreviewRead]:
    """Return a bounded, sanitized preview from the Parquet cache or verified raw file."""
    version = RepositoryService.get_version(db, current_user, dataset_id, version_id)
    if version.raw_storage_uri is None:
        raise ValidationError("This version has no stored raw artifact.", code="artifact_missing")
    raw_path = storage.verify_integrity(version.raw_storage_uri, version.sha256_checksum)
    parquet_path = (
        storage.resolve_uri(version.parquet_cache_uri)
        if version.parquet_cache_uri
        else None
    )
    columns, frame, source = profiling.load_preview_frame(
        raw_path, parquet_path, version.file_format, version.sheet_name, version.header_row
    )
    effective_limit = min(limit or settings.preview_default_rows, settings.preview_max_rows)
    return ApiResponse(
        data=profiling.build_preview(
            frame,
            columns,
            dataset_id=dataset_id,
            version_id=version_id,
            offset=offset,
            limit=effective_limit,
            source=source,
        ),
        meta=build_meta(),
    )


@router.get("/{dataset_id}/versions/{version_id}/download")
def download_version(
    dataset_id: UUID,
    version_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageService, Depends(get_storage)],
) -> FileResponse:
    """Stream the immutable original after a SHA-256 integrity check (no transformation)."""
    version = RepositoryService.get_version(db, current_user, dataset_id, version_id)
    if version.raw_storage_uri is None:
        raise ValidationError("This version has no stored raw artifact.", code="artifact_missing")
    path = storage.verify_integrity(version.raw_storage_uri, version.sha256_checksum)
    media_type = {
        "csv": "text/csv",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xls": "application/vnd.ms-excel",
    }.get(version.file_format, "application/octet-stream")
    return FileResponse(
        path,
        media_type=media_type,
        filename=version.original_filename,
    )


@router.get("/{dataset_id}/columns", response_model=ApiResponse[list[ColumnProfileRead]])
def list_columns(
    dataset_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    version_id: Annotated[UUID | None, Query()] = None,
) -> ApiResponse[list[ColumnProfileRead]]:
    """Return dynamic column profiles for the requested or latest version."""
    _version, columns = RepositoryService.list_columns(db, current_user, dataset_id, version_id)
    return ApiResponse(
        data=[ColumnProfileRead.model_validate(column) for column in columns],
        meta=build_meta(),
    )


@router.patch("/{dataset_id}/columns/{column_id}", response_model=ApiResponse[ColumnProfileRead])
def update_column_role(
    dataset_id: UUID,
    column_id: UUID,
    payload: ColumnRoleUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[ColumnProfileRead]:
    """Set user-owned semantic role and unit for a profiled column."""
    profile = RepositoryService.update_column_role(db, current_user, dataset_id, column_id, payload)
    return ApiResponse(data=ColumnProfileRead.model_validate(profile), meta=build_meta())


@router.get("/{dataset_id}/permissions", response_model=ApiResponse[list[DatasetPermissionRead]])
def list_permissions(
    dataset_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[list[DatasetPermissionRead]]:
    """List explicit ACL grants for a dataset."""
    rows = RepositoryService.list_permissions(db, current_user, dataset_id)
    data = [
        DatasetPermissionRead(
            id=permission.id,
            dataset_id=permission.dataset_id,
            user_id=permission.user_id,
            user_email=email,
            permission=permission.permission,
            granted_by=permission.granted_by,
            granted_at=permission.granted_at,
        )
        for permission, email in rows
    ]
    return ApiResponse(data=data, meta=build_meta())


@router.post(
    "/{dataset_id}/permissions",
    response_model=ApiResponse[DatasetPermissionRead],
    status_code=status.HTTP_201_CREATED,
)
def grant_permission(
    dataset_id: UUID,
    payload: PermissionGrantRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetPermissionRead]:
    """Grant or overwrite viewer/editor access for one researcher."""
    permission = RepositoryService.grant_permission(db, current_user, dataset_id, payload)
    email = db.get(User, permission.user_id).email
    return ApiResponse(
        data=DatasetPermissionRead(
            id=permission.id,
            dataset_id=permission.dataset_id,
            user_id=permission.user_id,
            user_email=email,
            permission=permission.permission,
            granted_by=permission.granted_by,
            granted_at=permission.granted_at,
        ),
        meta=build_meta(),
    )


@router.patch(
    "/{dataset_id}/permissions/{target_user_id}",
    response_model=ApiResponse[DatasetPermissionRead],
)
def update_permission(
    dataset_id: UUID,
    target_user_id: UUID,
    payload: PermissionUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[DatasetPermissionRead]:
    """Change an existing ACL entry between viewer and editor."""
    permission = RepositoryService.update_permission(
        db, current_user, dataset_id, target_user_id, payload.permission
    )
    email = db.get(User, permission.user_id).email
    return ApiResponse(
        data=DatasetPermissionRead(
            id=permission.id,
            dataset_id=permission.dataset_id,
            user_id=permission.user_id,
            user_email=email,
            permission=permission.permission,
            granted_by=permission.granted_by,
            granted_at=permission.granted_at,
        ),
        meta=build_meta(),
    )


@router.delete("/{dataset_id}/permissions/{target_user_id}", response_model=ApiResponse[dict[str, str]])
def revoke_permission(
    dataset_id: UUID,
    target_user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[dict[str, str]]:
    """Explicitly revoke one ACL grant; dataset content is never deleted."""
    RepositoryService.revoke_permission(db, current_user, dataset_id, target_user_id)
    return ApiResponse(
        data={"status": "permission_revoked"},
        meta=build_meta(),
    )
