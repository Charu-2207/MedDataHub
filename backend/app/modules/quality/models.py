"""Module 3 (4D Data Quality Assessment) ORM models."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import MYSQL_TABLE_ARGS, Base, UTCDateTime
from app.core.exceptions import CLINICAL_VALIDITY_DISCLAIMER


class QualityAssessment(Base):
    """Stores the four independent quality dimensions without collapsing into a single score."""

    __tablename__ = "quality_assessments"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rules_config: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    completeness_report: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    uniqueness_report: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    validity_report: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    consistency_report: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    clinical_validity_disclaimer: Mapped[str] = mapped_column(
        Text, nullable=False, default=CLINICAL_VALIDITY_DISCLAIMER
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
