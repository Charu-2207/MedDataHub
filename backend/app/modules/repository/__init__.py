"""Module 1: Dataset Repository."""

from collections.abc import Callable
from typing import Any

Registrar = Callable[[str, Callable[..., Any]], None]


def register_worker_handlers(register: Registrar | None = None) -> None:
    """Register Module 1 job handlers on the executing worker module's registry."""
    from app.core.job_models import JobType
    from app.modules.repository.worker_handlers import handle_ingest_profile

    if register is None:
        # Backward compatibility for direct callers outside the standalone worker.
        from app.worker import register_handler as register

    register(JobType.INGEST_PROFILE.value, handle_ingest_profile)
