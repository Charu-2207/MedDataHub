"""Module 6 (SynthMed) ORM models: generated synthetic datasets and 3D evaluations."""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import MYSQL_TABLE_ARGS, Base, UTCDateTime
from app.core.exceptions import CLINICAL_VALIDITY_DISCLAIMER


class SynthesizerType(str, enum.Enum):
    GAUSSIAN_COPULA = "gaussian_copula"
    CTGAN = "ctgan"
    TVAE = "tvae"


class SyntheticDataset(Base):
    """Generated synthetic tabular dataset derived from a source DatasetVersion."""

    __tablename__ = "synthetic_datasets"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    synthesizer_type: Mapped[str] = mapped_column(String(32), nullable=False)
    hyperparameters: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    selected_columns: Mapped[list[Any]] = mapped_column(nullable=False, default=list)
    num_rows_generated: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    evaluations: Mapped[list["SyntheticEvaluation"]] = relationship(
        "SyntheticEvaluation", back_populates="synthetic_dataset", cascade="all, delete-orphan"
    )


class SyntheticEvaluation(Base):
    """Independent Fidelity, Privacy, and Utility evaluation for a SyntheticDataset."""

    __tablename__ = "synthetic_evaluations"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    synthetic_dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("synthetic_datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fidelity_metrics: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    privacy_metrics: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    utility_metrics: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    evaluation_task_config: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)
    clinical_validity_disclaimer: Mapped[str] = mapped_column(
        Text, nullable=False, default=CLINICAL_VALIDITY_DISCLAIMER
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    synthetic_dataset: Mapped["SyntheticDataset"] = relationship(
        "SyntheticDataset", back_populates="evaluations"
    )
