"""Add user-provided optional dataset metadata columns and enforce required description.

Revision ID: 002_dataset_user_metadata
Revises: 001_initial_schema
Create Date: 2026-12-18 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "002_dataset_user_metadata"
down_revision: str | None = "001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("datasets", "description", existing_type=sa.Text(), nullable=False)
    op.add_column("datasets", sa.Column("dataset_source", sa.String(length=255), nullable=True))
    op.add_column("datasets", sa.Column("source_url", sa.String(length=512), nullable=True))
    op.add_column("datasets", sa.Column("collection_period", sa.String(length=128), nullable=True))
    op.add_column("datasets", sa.Column("population_description", sa.Text(), nullable=True))
    op.add_column("datasets", sa.Column("country_or_region", sa.String(length=128), nullable=True))
    op.add_column("datasets", sa.Column("intended_use", sa.Text(), nullable=True))
    op.add_column("datasets", sa.Column("target_variable", sa.String(length=128), nullable=True))
    op.add_column("datasets", sa.Column("prediction_task", sa.String(length=128), nullable=True))
    op.add_column("datasets", sa.Column("license_restrictions", sa.Text(), nullable=True))
    op.add_column("datasets", sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("datasets", "notes")
    op.drop_column("datasets", "license_restrictions")
    op.drop_column("datasets", "prediction_task")
    op.drop_column("datasets", "target_variable")
    op.drop_column("datasets", "intended_use")
    op.drop_column("datasets", "country_or_region")
    op.drop_column("datasets", "population_description")
    op.drop_column("datasets", "collection_period")
    op.drop_column("datasets", "source_url")
    op.drop_column("datasets", "dataset_source")
    op.alter_column("datasets", "description", existing_type=sa.Text(), nullable=True)
