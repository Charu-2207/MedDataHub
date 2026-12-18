"""Background job status polling endpoint (/api/v1/jobs)."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import ApiResponse, NotFoundError, PermissionDeniedError, build_meta
from app.core.job_models import ProcessingJob
from app.core.security import get_current_user, resolve_dataset_access
from app.modules.auth.models import User
from app.modules.repository.models import PermissionLevel

router = APIRouter(prefix="/jobs", tags=["Jobs"])


class JobStatusRead(BaseModel):
    id: UUID
    job_type: str
    status: str
    progress_pct: int
    dataset_id: UUID | None
    version_id: UUID | None
    result_entity_id: UUID | None
    result_summary: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = {"from_attributes": True}


@router.get("/{job_id}", response_model=ApiResponse[JobStatusRead])
def get_job_status(
    job_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApiResponse[JobStatusRead]:
    """Return job status if user created the job or has viewer+ permission on its dataset."""
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise NotFoundError("Processing job not found.", code="job_not_found")

    if job.created_by != current_user.id and current_user.role != "admin":
        if job.dataset_id is None:
            raise PermissionDeniedError("You do not have permission to view this job.")
        resolve_dataset_access(db, job.dataset_id, current_user, PermissionLevel.VIEWER.value)

    return ApiResponse(data=JobStatusRead.model_validate(job), meta=build_meta())
