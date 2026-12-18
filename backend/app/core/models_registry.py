"""Central model registry so Alembic and metadata utilities discover all ORM tables."""

from app.core.job_models import ProcessingJob
from app.modules.ai_readiness.models import AIReadinessAssessment
from app.modules.auth.models import User
from app.modules.etl.models import TransformationLog
from app.modules.population.models import PopulationAssessment
from app.modules.quality.models import QualityAssessment
from app.modules.repository.models import ColumnProfile, Dataset, DatasetPermission, DatasetVersion
from app.modules.synthmed.models import SyntheticDataset, SyntheticEvaluation

__all__ = [
    "AIReadinessAssessment",
    "ColumnProfile",
    "Dataset",
    "DatasetPermission",
    "DatasetVersion",
    "PopulationAssessment",
    "ProcessingJob",
    "QualityAssessment",
    "SyntheticDataset",
    "SyntheticEvaluation",
    "TransformationLog",
    "User",
]
