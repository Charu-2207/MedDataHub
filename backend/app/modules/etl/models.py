"""Module 2 (ETL & Harmonisation) ORM models."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import MYSQL_TABLE_ARGS, Base, UTCDateTime


class TransformationLog(Base):
    """Append-only audit record for every ETL transformation step between versions."""

    __tablename__ = "transformation_logs"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    target_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    operation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_columns: Mapped[list[Any]] = mapped_column(nullable=False, default=list)
    parameters: Mapped[dict[str, Any]] = mapped_column(nullable=False, default=dict)
    rows_before: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_after: Mapped[int] = mapped_column(Integer, nullable=False)
    cols_before: Mapped[int] = mapped_column(Integer, nullable=False)
    cols_after: Mapped[int] = mapped_column(Integer, nullable=False)
    executed_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
