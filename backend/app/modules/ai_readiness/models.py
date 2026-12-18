"""Module 5 (Task-Specific AI Readiness Assessment) ORM models."""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import MYSQL_TABLE_ARGS, Base, UTCDateTime
from app.core.exceptions import CLINICAL_VALIDITY_DISCLAIMER


class PredictionTaskType(str, enum.Enum):
    BINARY_CLASSIFICATION = "binary_classification"
    MULTICLASS_CLASSIFICATION = "multiclass_classification"
    REGRESSION = "regression"


class AIReadinessAssessment(Base):
    """Task-conditioned AI readiness evaluation for binary, multiclass, or regression tasks."""

    __tablename__ = "ai_readiness_assessments"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_column: Mapped[str] = mapped_column(String(255), nullable=False)
    feature_columns: Mapped[list[Any]] = mapped_column(nullable=False, default=list)
    readiness_status: Mapped[str] = mapped_column(String(32), nullable=False)
    checks_breakdown: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    recommendations: Mapped[list[Any]] = mapped_column(nullable=False, default=list)
    clinical_validity_disclaimer: Mapped[str] = mapped_column(
        Text, nullable=False, default=CLINICAL_VALIDITY_DISCLAIMER
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
