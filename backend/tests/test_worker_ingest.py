"""Phase 1D tests for INGEST_PROFILE registration, progress, failures, retries, and polling."""

import ast
import json
import os
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import worker as app_worker
from app.core.exceptions import RetryableDomainError
from app.core.job_models import JobStatus, ProcessingJob
from app.core.jobs import JobService
from app.core.storage import StorageService
from app.modules.repository import register_worker_handlers, worker_handlers
from app.modules.repository.models import ColumnProfile, DatasetVersion
from app.worker import process_single_job

CSV_CONTENT = b"patient_id,age,outcome\nP-001,54,1\nP-002,67,0\n"
METADATA = {
    "title": "Worker Cohort",
    "description": "De-identified cohort used for worker tests.",
    "medical_domain": "general",
}


def _stage_upload(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={"metadata_json": json.dumps(METADATA)},
        files={"file": ("worker_cohort.csv", CSV_CONTENT, "text/csv")},
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _patch_storage(monkeypatch, storage: StorageService) -> None:
    monkeypatch.setattr(worker_handlers, "_get_storage", lambda: storage)


def _load_worker_as_main_without_entrypoint() -> dict:
    """Execute app.worker source as __main__, omitting its external entrypoint block."""
    worker_path = Path(__file__).resolve().parents[1] / "app" / "worker.py"
    tree = ast.parse(worker_path.read_text(encoding="utf-8"))
    tree.body = [
        node
        for node in tree.body
        if not (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "__name__"
            and len(node.test.comparators) == 1
            and isinstance(node.test.comparators[0], ast.Constant)
            and node.test.comparators[0].value == "__main__"
        )
    ]
    namespace: dict = {
        "__name__": "__main__",
        "__file__": str(worker_path),
        "__package__": "app",
    }
    # Controlled execution of this repository's own worker source with the
    # external entrypoint removed; no jobs or database sessions are created.
    exec(compile(tree, str(worker_path), "exec"), namespace)  # noqa: S102
    return namespace


def test_register_worker_handlers_uses_supplied_registrar(monkeypatch) -> None:
    """The executing worker's registrar receives the INGEST_PROFILE handler."""
    monkeypatch.setattr(app_worker, "_JOB_HANDLERS", {})

    register_worker_handlers(app_worker.register_handler)

    assert sorted(app_worker._JOB_HANDLERS) == ["ingest_profile"]
    assert app_worker._JOB_HANDLERS["ingest_profile"] is worker_handlers.handle_ingest_profile


def test_register_worker_handlers_keeps_backward_compatible_fallback(monkeypatch) -> None:
    """Direct callers without a registrar still register on app.worker."""
    monkeypatch.setattr(app_worker, "_JOB_HANDLERS", {})

    register_worker_handlers()

    assert sorted(app_worker._JOB_HANDLERS) == ["ingest_profile"]
    assert app_worker._JOB_HANDLERS["ingest_profile"] is worker_handlers.handle_ingest_profile


def test_worker_startup_registers_handler_in_executing_main_module(monkeypatch) -> None:
    """Simulate `python -m app.worker` registration without running a real worker."""
    namespace = _load_worker_as_main_without_entrypoint()
    assert namespace["__name__"] == "__main__"

    class _Settings:
        log_level = "INFO"
        worker_job_lease_seconds = 600
        worker_poll_interval_seconds = 0.0

    class _Session:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return False

    namespace["get_settings"] = lambda: _Settings()
    namespace["configure_logging"] = lambda *_args, **_kwargs: None
    namespace["SessionLocal"] = lambda: _Session()
    namespace["signal"] = SimpleNamespace(
        signal=lambda *_args: None, SIGINT=2, SIGTERM=15
    )
    namespace["time"] = SimpleNamespace(sleep=lambda *_args: None)
    namespace["_SHUTDOWN_REQUESTED"] = False

    monkeypatch.setattr(
        namespace["JobService"], "fail_stale_jobs", lambda *_args, **_kwargs: 0
    )

    def _claim_none(*_args, **_kwargs):
        namespace["_SHUTDOWN_REQUESTED"] = True

    monkeypatch.setattr(namespace["JobService"], "claim_next_job", _claim_none)

    namespace["run_worker_loop"]()

    assert sorted(namespace["_JOB_HANDLERS"]) == ["ingest_profile"]
    assert namespace["_JOB_HANDLERS"]["ingest_profile"] is worker_handlers.handle_ingest_profile
    assert namespace["_JOB_HANDLERS"] is not app_worker._JOB_HANDLERS


REQUIRED_ORM_TABLES = {
    "ai_readiness_assessments",
    "column_profiles",
    "dataset_permissions",
    "dataset_versions",
    "datasets",
    "population_assessments",
    "processing_jobs",
    "quality_assessments",
    "synthetic_datasets",
    "synthetic_evaluations",
    "transformation_logs",
    "users",
}


def test_worker_module_load_registers_all_orm_tables() -> None:
    """Reproduce standalone worker startup in a fresh interpreter and check Base.metadata."""
    backend_root = Path(__file__).resolve().parents[1]
    script = """
from app.core.database import Base
from app.worker import run_worker_loop  # noqa: F401

required = {
    "ai_readiness_assessments", "column_profiles", "dataset_permissions",
    "dataset_versions", "datasets", "population_assessments", "processing_jobs",
    "quality_assessments", "synthetic_datasets", "synthetic_evaluations",
    "transformation_logs", "users",
}
missing = sorted(required - set(Base.metadata.tables))
if missing:
    raise SystemExit("missing ORM tables: " + ", ".join(missing))
print("registered ORM tables:", len(Base.metadata.tables))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert "registered ORM tables: 12" in result.stdout


def test_worker_can_claim_and_commit_ingest_profile_on_test_database(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
    monkeypatch,
) -> None:
    """Worker claiming and INGEST_PROFILE commits must work on meddatahub_test."""
    bind = db_session.get_bind()
    assert make_url(bind.url).database == "meddatahub_test"

    _patch_storage(monkeypatch, tmp_storage)
    staged = _stage_upload(upload_client, registered_user[1])
    register_worker_handlers()

    claimed = JobService.claim_next_job(db_session, worker_id="worker-model-regression")
    assert claimed is not None
    assert claimed.id == uuid.UUID(staged["job_id"])
    assert claimed.status == JobStatus.RUNNING.value

    with Session(bind) as observer:
        persisted_claim = observer.get(ProcessingJob, claimed.id)
        assert persisted_claim is not None
        assert persisted_claim.status == JobStatus.RUNNING.value

    process_single_job(db_session, claimed)

    with Session(bind) as observer:
        persisted_result = observer.get(ProcessingJob, claimed.id)
        assert persisted_result is not None
        assert persisted_result.status == JobStatus.COMPLETED.value
        assert persisted_result.progress_pct == 100
        assert persisted_result.result_summary is not None
        assert persisted_result.result_summary["columns_profiled"] == 3


def test_registered_handler_profiles_version_and_tracks_progress(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
    monkeypatch,
) -> None:
    _email, headers, _user_id = registered_user
    _patch_storage(monkeypatch, tmp_storage)
    staged = _stage_upload(upload_client, headers)
    job = db_session.get(ProcessingJob, uuid.UUID(staged["job_id"]))
    assert job is not None
    claimed = JobService.claim_next_job(db_session, worker_id="worker-phase1d")
    assert claimed is not None
    assert claimed.id == job.id

    register_worker_handlers()
    process_single_job(db_session, claimed)

    db_session.refresh(claimed)
    assert claimed.status == JobStatus.COMPLETED.value
    assert claimed.progress_pct == 100
    assert claimed.result_summary is not None
    assert claimed.result_summary["row_count"] == 2
    assert claimed.result_summary["column_count"] == 3
    assert "P-001" not in json.dumps(claimed.result_summary)

    version = db_session.get(DatasetVersion, uuid.UUID(staged["version_id"]))
    assert version is not None
    assert version.row_count == 2
    assert version.column_count == 3
    assert version.parquet_cache_uri is not None
    assert (tmp_storage.root / version.parquet_cache_uri).is_file()
    profiles = db_session.query(ColumnProfile).filter_by(version_id=version.id).all()
    assert len(profiles) == 3
    assert {profile.semantic_role for profile in profiles} >= {"identifier", "age", "target"}


def test_checksum_failure_marks_job_failed_without_data_values(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
    monkeypatch,
) -> None:
    _email, headers, _user_id = registered_user
    _patch_storage(monkeypatch, tmp_storage)
    staged = _stage_upload(upload_client, headers)
    version = db_session.get(DatasetVersion, uuid.UUID(staged["version_id"]))
    assert version is not None
    assert version.raw_storage_uri is not None
    raw_path = tmp_storage.resolve_uri(version.raw_storage_uri)
    os.chmod(raw_path, stat.S_IREAD | stat.S_IWRITE)
    raw_path.write_bytes(b"\xff\xfe\x00corrupted")

    claimed = JobService.claim_next_job(db_session, worker_id="worker-corrupt")
    assert claimed is not None
    register_worker_handlers()
    process_single_job(db_session, claimed)

    db_session.refresh(claimed)
    assert claimed.status == JobStatus.FAILED.value
    assert claimed.error_code == "checksum_mismatch"
    assert claimed.error_message is not None
    assert "P-001" not in claimed.error_message


def test_transient_failure_requeues_job_then_succeeds(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
    monkeypatch,
) -> None:
    _email, headers, _user_id = registered_user
    _patch_storage(monkeypatch, tmp_storage)
    _stage_upload(upload_client, headers)
    claimed = JobService.claim_next_job(db_session, worker_id="worker-retry")
    assert claimed is not None
    register_worker_handlers()

    def _transient(*_args, **_kwargs):
        raise RetryableDomainError(
            "Raw artifact temporarily unavailable.", code="artifact_unavailable"
        )

    with monkeypatch.context() as scoped:
        scoped.setattr(worker_handlers.profiling, "load_dataframe", _transient)
        process_single_job(db_session, claimed)

    db_session.refresh(claimed)
    assert claimed.status == JobStatus.QUEUED.value
    assert claimed.retry_count == 1
    assert claimed.error_code == "artifact_unavailable"

    reclaimed = JobService.claim_next_job(db_session, worker_id="worker-retry")
    assert reclaimed is not None
    process_single_job(db_session, reclaimed)
    db_session.refresh(reclaimed)
    assert reclaimed.status == JobStatus.COMPLETED.value
    assert reclaimed.retry_count == 1


def test_job_status_polling_enforces_dataset_acl(
    upload_client: TestClient, registered_user, second_user
) -> None:
    _owner_email, owner_headers, _owner_id = registered_user
    peer_email, peer_headers, _peer_id = second_user
    staged = _stage_upload(upload_client, owner_headers)
    job_id = staged["job_id"]

    owner_view = upload_client.get(f"/api/v1/jobs/{job_id}", headers=owner_headers)
    assert owner_view.status_code == 200
    assert owner_view.json()["data"]["status"] == JobStatus.QUEUED.value
    assert owner_view.json()["data"]["progress_pct"] == 0

    denied = upload_client.get(f"/api/v1/jobs/{job_id}", headers=peer_headers)
    assert denied.status_code == 403

    grant = upload_client.post(
        f"/api/v1/datasets/{staged['dataset_id']}/permissions",
        headers=owner_headers,
        json={"user_email": peer_email, "permission": "viewer"},
    )
    assert grant.status_code == 201
    shared_view = upload_client.get(f"/api/v1/jobs/{job_id}", headers=peer_headers)
    assert shared_view.status_code == 200


def test_unregistered_job_type_fails_explicitly(
    db_session: Session, registered_user
) -> None:
    _email, _headers, user_id = registered_user
    JobService.enqueue(
        db_session,
        job_type="not_a_registered_type",
        created_by=uuid.UUID(user_id),
        max_retries=0,
    )
    claimed = JobService.claim_next_job(db_session, worker_id="worker-unknown")
    assert claimed is not None
    register_worker_handlers()
    process_single_job(db_session, claimed)

    db_session.refresh(claimed)
    assert claimed.status == JobStatus.FAILED.value
    assert claimed.error_code == "unregistered_job_type"
