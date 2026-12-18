"""Module 1 (Dataset Repository) ORM models: datasets, ACLs, immutable versions, dynamic profiles."""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import MYSQL_TABLE_ARGS, Base, UTCDateTime


class PermissionLevel(str, enum.Enum):
    VIEWER = "viewer"
    EDITOR = "editor"


class OriginType(str, enum.Enum):
    RAW_UPLOAD = "raw_upload"
    ETL_DERIVED = "etl_derived"


class Dataset(Base):
    """Logical medical dataset container owning immutable versions and sharing ACLs."""

    __tablename__ = "datasets"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    medical_domain: Mapped[str] = mapped_column(String(100), nullable=False, default="general")
    dataset_source: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    collection_period: Mapped[str | None] = mapped_column(String(128), nullable=True)
    population_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    country_or_region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    intended_use: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_variable: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prediction_task: Mapped[str | None] = mapped_column(String(128), nullable=True)
    license_restrictions: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "dataset_versions.id",
            use_alter=True,
            name="fk_datasets_latest_version_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    versions: Mapped[list["DatasetVersion"]] = relationship(
        "DatasetVersion",
        back_populates="dataset",
        foreign_keys="DatasetVersion.dataset_id",
        order_by="DatasetVersion.version_number",
    )
    permissions: Mapped[list["DatasetPermission"]] = relationship(
        "DatasetPermission",
        back_populates="dataset",
        cascade="all, delete-orphan",
    )


class DatasetPermission(Base):
    """Dataset-level sharing permission (viewer or editor)."""

    __tablename__ = "dataset_permissions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "user_id", name="uq_dataset_user_permission"),
        MYSQL_TABLE_ARGS,
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission: Mapped[str] = mapped_column(String(32), nullable=False, default=PermissionLevel.VIEWER.value)
    granted_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="permissions")


class DatasetVersion(Base):
    """Immutable dataset version snapshot (v1-raw or ETL-derived child version)."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version_number", name="uq_dataset_version_number"),
        MYSQL_TABLE_ARGS,
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_tag: Mapped[str] = mapped_column(String(100), nullable=False)
    origin_type: Mapped[str] = mapped_column(String(32), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False)
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    header_row: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    raw_storage_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    processed_storage_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    parquet_cache_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)

    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    dataset: Mapped["Dataset"] = relationship(
        "Dataset", back_populates="versions", foreign_keys=[dataset_id]
    )
    columns: Mapped[list["ColumnProfile"]] = relationship(
        "ColumnProfile",
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="ColumnProfile.column_index",
    )


class ColumnProfile(Base):
    """Dynamic per-column profile and user semantic role mapping (no hardcoded schemas)."""

    __tablename__ = "column_profiles"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_index: Mapped[int] = mapped_column(Integer, nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    inferred_dtype: Mapped[str] = mapped_column(String(64), nullable=False)
    semantic_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    null_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    null_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unique_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_stats: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)

    version: Mapped["DatasetVersion"] = relationship("DatasetVersion", back_populates="columns")
