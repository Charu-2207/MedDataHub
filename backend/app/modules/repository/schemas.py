"""Pydantic request/response schemas for Module 1 (Dataset Repository)."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

PermissionValue = Literal["viewer", "editor"]
SEMANTIC_ROLES = (
    "identifier",
    "age",
    "sex",
    "gender",
    "date",
    "target",
    "feature",
    "demographic",
    "measurement",
    "free_text",
    "unknown",
)
SemanticRole = Literal[
    "identifier",
    "age",
    "sex",
    "gender",
    "date",
    "target",
    "feature",
    "demographic",
    "measurement",
    "free_text",
    "unknown",
]


class DatasetMetadataBase(BaseModel):
    """User-provided dataset metadata shared by create, update, and read models."""

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    medical_domain: str = Field(min_length=1, max_length=100)
    dataset_source: str | None = Field(default=None, max_length=255)
    source_url: str | None = Field(default=None, max_length=512)
    collection_period: str | None = Field(default=None, max_length=128)
    population_description: str | None = Field(default=None)
    country_or_region: str | None = Field(default=None, max_length=128)
    intended_use: str | None = Field(default=None)
    target_variable: str | None = Field(default=None, max_length=128)
    prediction_task: str | None = Field(default=None, max_length=128)
    license_restrictions: str | None = Field(default=None)
    notes: str | None = Field(default=None)


class DatasetCreate(DatasetMetadataBase):
    """Metadata used when creating a logical dataset container."""


class DatasetMetadataUpdate(BaseModel):
    """Partial metadata update; only explicitly provided fields are applied."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1)
    medical_domain: str | None = Field(default=None, min_length=1, max_length=100)
    dataset_source: str | None = Field(default=None, max_length=255)
    source_url: str | None = Field(default=None, max_length=512)
    collection_period: str | None = Field(default=None, max_length=128)
    population_description: str | None = Field(default=None)
    country_or_region: str | None = Field(default=None, max_length=128)
    intended_use: str | None = Field(default=None)
    target_variable: str | None = Field(default=None, max_length=128)
    prediction_task: str | None = Field(default=None, max_length=128)
    license_restrictions: str | None = Field(default=None)
    notes: str | None = Field(default=None)


class DatasetRead(DatasetMetadataBase):
    """Dataset container as returned by the repository API."""

    id: UUID
    owner_id: UUID
    latest_version_id: UUID | None
    is_archived: bool
    version_count: int = 0
    effective_permission: str = "viewer"
    created_at: datetime
    updated_at: datetime


class DatasetVersionRead(BaseModel):
    """Immutable dataset version metadata (never mutated in place)."""

    id: UUID
    dataset_id: UUID
    parent_version_id: UUID | None
    version_number: int
    version_tag: str
    origin_type: str
    original_filename: str
    file_format: str
    sheet_name: str | None
    header_row: int
    raw_storage_uri: str | None
    has_parquet_cache: bool = False
    sha256_checksum: str
    file_size_bytes: int
    row_count: int | None
    column_count: int | None
    created_by: UUID
    created_at: datetime

    model_config = {"from_attributes": True}


class ColumnProfileRead(BaseModel):
    """Dynamic profile for one source column."""

    id: UUID
    version_id: UUID
    column_index: int
    original_name: str
    normalized_name: str
    inferred_dtype: str
    semantic_role: str | None
    unit: str | None
    null_count: int
    null_percentage: float
    unique_count: int
    summary_stats: dict[str, Any]

    model_config = {"from_attributes": True}


class DatasetPermissionRead(BaseModel):
    """Effective ACL entry for one researcher."""

    id: UUID
    dataset_id: UUID
    user_id: UUID
    user_email: EmailStr | None
    permission: str
    granted_by: UUID
    granted_at: datetime


class PermissionGrantRequest(BaseModel):
    """Grant or overwrite a dataset-level permission by researcher email."""

    user_email: EmailStr
    permission: PermissionValue


class PermissionUpdateRequest(BaseModel):
    """Change an existing ACL entry between viewer and editor."""

    permission: PermissionValue


class ColumnRoleUpdateRequest(BaseModel):
    """User-owned semantic metadata for a profiled column (never changes source data)."""

    semantic_role: SemanticRole | None = None
    unit: str | None = Field(default=None, max_length=64)


class PreviewRead(BaseModel):
    """Bounded, sanitized data preview for authorized researchers."""

    dataset_id: UUID
    version_id: UUID
    columns: list[str]
    rows: list[list[str | None]]
    offset: int
    limit: int
    total_rows: int
    truncated: bool
    source: str


class UploadInspectionRead(BaseModel):
    """Header/sheet information gathered before an upload is committed."""

    file_format: str
    sheet_names: list[str]
    default_sheet: str | None
    sheet_name: str | None
    header_row: int
    headers: list[str]
    column_count: int


class UploadAcceptedRead(BaseModel):
    """Identifier of the immutable version and its queued ingestion job."""

    dataset_id: UUID
    version_id: UUID
    job_id: UUID
    status: str
    message: str


class PaginationMeta(BaseModel):
    total: int
    limit: int
    offset: int
