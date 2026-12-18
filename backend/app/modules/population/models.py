"""Module 4 (Population Representation Assessment) ORM models."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Float, ForeignKey, Integer, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import MYSQL_TABLE_ARGS, Base, UTCDateTime
from app.core.exceptions import CLINICAL_VALIDITY_DISCLAIMER


class PopulationAssessment(Base):
    """Demographic marginal and intersectional representation metrics for a dataset version."""

    __tablename__ = "population_assessments"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    demographic_mapping: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    min_subgroup_threshold_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    min_subgroup_count: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    subgroup_distributions: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    intersectional_counts: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    underrepresentation_flags: Mapped[list[Any]] = mapped_column(nullable=False, default=list)
    clinical_validity_disclaimer: Mapped[str] = mapped_column(
        Text, nullable=False, default=CLINICAL_VALIDITY_DISCLAIMER
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
