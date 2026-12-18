"""Repository domain services: dataset CRUD, metadata, versions, ACLs, and column roles."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from app.core.security import resolve_dataset_access
from app.modules.auth.models import User
from app.modules.repository.models import (
    ColumnProfile,
    Dataset,
    DatasetPermission,
    DatasetVersion,
    PermissionLevel,
)
from app.modules.repository.schemas import (
    DatasetMetadataUpdate,
    DatasetRead,
    PermissionGrantRequest,
)

OWNER_ROLE = "owner"
REQUIRED_METADATA_FIELDS = ("title", "description", "medical_domain")


class RepositoryService:
    """Non-destructive operations on logical datasets and their immutable versions."""

    @staticmethod
    def create_dataset(
        db: Session,
        user: User,
        payload,
        *,
        commit: bool = True,
    ) -> Dataset:
        """Create a dataset container from user-provided metadata."""
        dataset = Dataset(owner_id=user.id, **payload.model_dump())
        db.add(dataset)
        if commit:
            db.commit()
            db.refresh(dataset)
        else:
            db.flush()
        return dataset

    @staticmethod
    def effective_role(db: Session, dataset: Dataset, user: User) -> str:
        """Return the caller's effective role without applying archive visibility rules."""
        if dataset.owner_id == user.id or user.role == "admin":
            return OWNER_ROLE
        perm = db.scalar(
            select(DatasetPermission).where(
                DatasetPermission.dataset_id == dataset.id,
                DatasetPermission.user_id == user.id,
            )
        )
        return perm.permission if perm is not None else "none"

    @staticmethod
    def get_dataset(
        db: Session,
        user: User,
        dataset_id: UUID,
        required_level: str = PermissionLevel.VIEWER.value,
        *,
        allow_archived: bool = False,
    ) -> tuple[Dataset, str]:
        """Resolve a dataset and enforce ACL visibility (archived rows are not silently deleted)."""
        if not allow_archived:
            return resolve_dataset_access(db, dataset_id, user, required_level)

        dataset = db.get(Dataset, dataset_id)
        if dataset is None:
            raise NotFoundError("Dataset not found.", code="dataset_not_found")
        role = RepositoryService.effective_role(db, dataset, user)
        if role == "none":
            raise PermissionDeniedError("You do not have access to this dataset.")
        if role != OWNER_ROLE:
            raise PermissionDeniedError(
                "Only the dataset owner or an administrator can perform this operation."
            )
        return dataset, role

    @staticmethod
    def list_datasets(
        db: Session,
        user: User,
        *,
        include_archived: bool = False,
        search: str | None = None,
        medical_domain: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[DatasetRead], int]:
        """List only datasets the caller owns or has an explicit ACL entry for."""
        conditions = []
        if not include_archived:
            conditions.append(Dataset.is_archived.is_(False))
        if search:
            pattern = f"%{search.strip()}%"
            conditions.append(
                or_(Dataset.title.like(pattern), Dataset.description.like(pattern))
            )
        if medical_domain:
            conditions.append(Dataset.medical_domain == medical_domain)

        statements = []
        if user.role != "admin":
            shared_ids = select(DatasetPermission.dataset_id).where(
                DatasetPermission.user_id == user.id
            )
            statements.append(or_(Dataset.owner_id == user.id, Dataset.id.in_(shared_ids)))

        stmt = select(Dataset).where(*conditions, *statements)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = db.scalars(
            stmt.order_by(Dataset.updated_at.desc(), Dataset.id)
            .limit(limit)
            .offset(offset)
        ).all()

        permission_rows = db.scalars(
            select(DatasetPermission).where(DatasetPermission.user_id == user.id)
        ).all()
        permissions = {row.dataset_id: row.permission for row in permission_rows}
        version_counts = dict(
            db.execute(
                select(DatasetVersion.dataset_id, func.count(DatasetVersion.id))
                .where(DatasetVersion.dataset_id.in_([row.id for row in rows]))
                .group_by(DatasetVersion.dataset_id)
            ).all()
        )

        result = []
        for row in rows:
            role = OWNER_ROLE if row.owner_id == user.id or user.role == "admin" else permissions.get(row.id, "none")
            result.append(
                RepositoryService.to_read(
                    row,
                    role,
                    version_counts.get(row.id, 0),
                )
            )
        return result, total

    @staticmethod
    def to_read(dataset: Dataset, role: str, version_count: int) -> DatasetRead:
        """Convert an ORM dataset to its API representation with derived fields."""
        values = {
            field: getattr(dataset, field)
            for field in DatasetRead.model_fields
            if hasattr(dataset, field)
        }
        values["version_count"] = version_count
        values["effective_permission"] = role
        return DatasetRead.model_validate(values)

    @staticmethod
    def update_metadata(
        db: Session,
        user: User,
        dataset_id: UUID,
        payload: DatasetMetadataUpdate,
    ) -> Dataset:
        """Apply only explicitly supplied metadata fields; source data is untouched."""
        dataset, _ = RepositoryService.get_dataset(
            db, user, dataset_id, PermissionLevel.EDITOR.value
        )
        values = payload.model_dump(exclude_unset=True)
        for field in REQUIRED_METADATA_FIELDS:
            if field in values and values[field] is None:
                raise ValidationError(f"'{field}' cannot be null.", code="invalid_metadata")
        for field, value in values.items():
            setattr(dataset, field, value)
        dataset.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(dataset)
        return dataset

    @staticmethod
    def set_archived(
        db: Session,
        user: User,
        dataset_id: UUID,
        *,
        archived: bool,
    ) -> Dataset:
        """Archive or restore a dataset without deleting any rows or versions."""
        dataset, _ = RepositoryService.get_dataset(
            db,
            user,
            dataset_id,
            OWNER_ROLE,
            allow_archived=True,
        )
        dataset.is_archived = archived
        dataset.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(dataset)
        return dataset

    @staticmethod
    def list_versions(db: Session, user: User, dataset_id: UUID) -> list[DatasetVersion]:
        dataset, _ = RepositoryService.get_dataset(db, user, dataset_id)
        return list(
            db.scalars(
                select(DatasetVersion)
                .where(DatasetVersion.dataset_id == dataset.id)
                .order_by(DatasetVersion.version_number.desc())
            ).all()
        )

    @staticmethod
    def get_version(
        db: Session,
        user: User,
        dataset_id: UUID,
        version_id: UUID,
    ) -> DatasetVersion:
        dataset, _ = RepositoryService.get_dataset(db, user, dataset_id)
        version = db.get(DatasetVersion, version_id)
        if version is None or version.dataset_id != dataset.id:
            raise NotFoundError("Dataset version not found.", code="version_not_found")
        return version

    @staticmethod
    def latest_version(db: Session, dataset_id: UUID) -> DatasetVersion | None:
        return db.scalar(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == dataset_id)
            .order_by(DatasetVersion.version_number.desc())
            .limit(1)
        )

    @staticmethod
    def list_permissions(db: Session, user: User, dataset_id: UUID):
        """Return ACL entries with researcher email for display (owner/admin only read all)."""
        dataset, _ = RepositoryService.get_dataset(db, user, dataset_id)
        rows = db.execute(
            select(DatasetPermission, User.email)
            .join(User, User.id == DatasetPermission.user_id)
            .where(DatasetPermission.dataset_id == dataset.id)
            .order_by(DatasetPermission.granted_at)
        ).all()
        return rows

    @staticmethod
    def grant_permission(
        db: Session,
        user: User,
        dataset_id: UUID,
        payload: PermissionGrantRequest,
    ) -> DatasetPermission:
        """Create or update one explicit ACL entry; owner/admin only."""
        dataset, _ = RepositoryService.get_dataset(
            db, user, dataset_id, OWNER_ROLE, allow_archived=True
        )
        target = db.scalar(select(User).where(User.email == str(payload.user_email).lower()))
        if target is None:
            raise NotFoundError("Researcher account not found.", code="user_not_found")
        if target.id == dataset.owner_id:
            raise ValidationError("The dataset owner already has full access.", code="owner_permission")

        permission = db.scalar(
            select(DatasetPermission).where(
                DatasetPermission.dataset_id == dataset.id,
                DatasetPermission.user_id == target.id,
            )
        )
        if permission is None:
            permission = DatasetPermission(
                dataset_id=dataset.id,
                user_id=target.id,
                permission=payload.permission,
                granted_by=user.id,
            )
            db.add(permission)
        else:
            permission.permission = payload.permission
            permission.granted_by = user.id
        db.commit()
        db.refresh(permission)
        return permission

    @staticmethod
    def update_permission(
        db: Session,
        user: User,
        dataset_id: UUID,
        target_user_id: UUID,
        permission_value: str,
    ) -> DatasetPermission:
        dataset, _ = RepositoryService.get_dataset(
            db, user, dataset_id, OWNER_ROLE, allow_archived=True
        )
        permission = db.scalar(
            select(DatasetPermission).where(
                DatasetPermission.dataset_id == dataset.id,
                DatasetPermission.user_id == target_user_id,
            )
        )
        if permission is None:
            raise NotFoundError("Permission entry not found.", code="permission_not_found")
        permission.permission = permission_value
        permission.granted_by = user.id
        db.commit()
        db.refresh(permission)
        return permission

    @staticmethod
    def revoke_permission(
        db: Session,
        user: User,
        dataset_id: UUID,
        target_user_id: UUID,
    ) -> None:
        """Explicitly revoke sharing only; dataset rows and versions are never removed."""
        dataset, _ = RepositoryService.get_dataset(
            db, user, dataset_id, OWNER_ROLE, allow_archived=True
        )
        permission = db.scalar(
            select(DatasetPermission).where(
                DatasetPermission.dataset_id == dataset.id,
                DatasetPermission.user_id == target_user_id,
            )
        )
        if permission is None:
            raise NotFoundError("Permission entry not found.", code="permission_not_found")
        db.delete(permission)
        db.commit()

    @staticmethod
    def list_columns(
        db: Session,
        user: User,
        dataset_id: UUID,
        version_id: UUID | None = None,
    ) -> tuple[DatasetVersion, list[ColumnProfile]]:
        """List dynamic column profiles for the requested (or latest) version."""
        dataset, _ = RepositoryService.get_dataset(db, user, dataset_id)
        version = RepositoryService.get_version(db, user, dataset_id, version_id) if version_id else None
        if version is None:
            version = RepositoryService.latest_version(db, dataset.id)
        if version is None:
            raise NotFoundError("No profiled dataset version exists.", code="version_not_found")
        columns = list(
            db.scalars(
                select(ColumnProfile)
                .where(ColumnProfile.version_id == version.id)
                .order_by(ColumnProfile.column_index)
            ).all()
        )
        return version, columns

    @staticmethod
    def update_column_role(
        db: Session,
        user: User,
        dataset_id: UUID,
        column_id: UUID,
        payload,
    ) -> ColumnProfile:
        """Update only user-owned semantic labels; never alter source data or profiles' stats."""
        RepositoryService.get_dataset(db, user, dataset_id, PermissionLevel.EDITOR.value)
        profile = db.get(ColumnProfile, column_id)
        if profile is None:
            raise NotFoundError("Column profile not found.", code="column_not_found")
        version = db.get(DatasetVersion, profile.version_id)
        if version is None or version.dataset_id != dataset_id:
            raise NotFoundError("Column profile not found.", code="column_not_found")
        for field, value in payload.model_dump(exclude_unset=True).items():
            setattr(profile, field, value)
        db.commit()
        db.refresh(profile)
        return profile
