"""Phase 0 tests for StorageService immutability, MySQL schema, and InnoDB job locking."""

import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import IntegrityError, ResourceLimitError, ValidationError
from app.core.job_models import JobStatus, JobType
from app.core.jobs import JobService
from app.core.storage import StorageService
from app.modules.auth.models import User
from app.modules.repository.models import Dataset, DatasetVersion, OriginType


def test_storage_raw_write_once_and_sha256_verification(tmp_storage: StorageService) -> None:
    dataset_id = uuid.uuid4()
    version_id = uuid.uuid4()
    payload = b"patient_id,age,outcome\n1,54,0\n2,67,1\n"

    rel_uri, sha256_hex, total_bytes = tmp_storage.write_raw_once(
        dataset_id=dataset_id,
        version_id=version_id,
        extension="csv",
        stream=io.BytesIO(payload),
        max_bytes=1024,
    )
    assert total_bytes == len(payload)
    assert rel_uri.startswith(f"raw/{dataset_id}/")

    verified_path = tmp_storage.verify_integrity(rel_uri, sha256_hex)
    assert verified_path.read_bytes() == payload

    with pytest.raises(IntegrityError):
        tmp_storage.write_raw_once(
            dataset_id=dataset_id,
            version_id=version_id,
            extension="csv",
            stream=io.BytesIO(payload),
            max_bytes=1024,
        )

    with pytest.raises(IntegrityError):
        tmp_storage.verify_integrity(rel_uri, "0" * 64)


def test_storage_enforces_upload_limit_and_blocks_path_traversal(tmp_storage: StorageService) -> None:
    dataset_id = uuid.uuid4()
    version_id = uuid.uuid4()

    with pytest.raises(ResourceLimitError):
        tmp_storage.write_raw_once(
            dataset_id=dataset_id,
            version_id=version_id,
            extension="csv",
            stream=io.BytesIO(b"x" * 2048),
            max_bytes=1024,
        )

    with pytest.raises(ValidationError):
        tmp_storage.resolve_uri("../../etc/passwd")

    with pytest.raises(ValidationError):
        tmp_storage.write_artifact("raw", dataset_id, "hack.csv", b"1,2,3")


def test_all_12_tables_and_circular_fk_mysql(db_session: Session) -> None:
    inspector = inspect(db_session.bind)
    tables = set(inspector.get_table_names())
    expected_tables = {
        "users",
        "datasets",
        "dataset_permissions",
        "dataset_versions",
        "column_profiles",
        "transformation_logs",
        "quality_assessments",
        "population_assessments",
        "ai_readiness_assessments",
        "synthetic_datasets",
        "synthetic_evaluations",
        "processing_jobs",
    }
    assert expected_tables.issubset(tables)

    user = User(email="schema@med.org", password_hash="hash", full_name="Schema Tester")
    db_session.add(user)
    db_session.commit()

    ds = Dataset(
        owner_id=user.id,
        title="Diabetes Cohort",
        description="Type 2 diabetes cohort schema verification fixture.",
        medical_domain="endocrinology",
    )
    db_session.add(ds)
    db_session.commit()

    ver = DatasetVersion(
        dataset_id=ds.id,
        version_number=1,
        version_tag="v1-raw",
        origin_type=OriginType.RAW_UPLOAD.value,
        original_filename="diabetes.csv",
        file_format="csv",
        sha256_checksum="a" * 64,
        file_size_bytes=512,
        created_by=user.id,
    )
    db_session.add(ver)
    db_session.commit()

    ds.latest_version_id = ver.id
    db_session.commit()
    db_session.refresh(ds)
    assert ds.latest_version_id == ver.id


def test_job_queue_enqueue_claim_retry_and_stale_recovery_mysql(db_session: Session) -> None:
    user = User(email="worker_test@med.org", password_hash="hash", full_name="Worker Tester")
    db_session.add(user)
    db_session.commit()

    job = JobService.enqueue(
        db_session,
        job_type=JobType.INGEST_PROFILE.value,
        created_by=user.id,
        payload={"sheet_name": "Sheet1"},
        max_retries=1,
    )
    assert job.status == JobStatus.QUEUED.value

    claimed = JobService.claim_next_job(db_session, worker_id="test-worker-1")
    assert claimed is not None
    assert claimed.id == job.id
    assert claimed.status == JobStatus.RUNNING.value

    assert JobService.claim_next_job(db_session, worker_id="test-worker-2") is None

    # Simulate stale heartbeat -> first timeout re-queues because max_retries=1
    claimed.heartbeat_at = datetime.now(UTC) - timedelta(seconds=3600)
    db_session.commit()

    recovered = JobService.fail_stale_jobs(db_session, lease_seconds=600)
    assert recovered == 1
    db_session.refresh(claimed)
    assert claimed.status == JobStatus.QUEUED.value
    assert claimed.retry_count == 1

    # Claim again and time out -> now exceeds max_retries so transitions to FAILED
    reclaimed = JobService.claim_next_job(db_session, worker_id="test-worker-2")
    assert reclaimed is not None
    reclaimed.heartbeat_at = datetime.now(UTC) - timedelta(seconds=3600)
    db_session.commit()

    recovered_final = JobService.fail_stale_jobs(db_session, lease_seconds=600)
    assert recovered_final == 1
    db_session.refresh(reclaimed)
    assert reclaimed.status == JobStatus.FAILED.value
    assert reclaimed.error_code == "worker_lease_expired"


def test_concurrent_workers_skip_locked_mysql(mysql_engine: Engine, db_session: Session) -> None:
    user = User(email="concurrent@med.org", password_hash="hash", full_name="Concurrent Tester")
    db_session.add(user)
    db_session.commit()

    total_jobs = 6
    expected_ids = {
        JobService.enqueue(
            db_session,
            job_type=JobType.RUN_QUALITY.value,
            created_by=user.id,
            payload={"idx": idx},
        ).id
        for idx in range(total_jobs)
    }

    SessionFactory = sessionmaker(
        bind=mysql_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    def worker_consume(worker_name: str) -> list[uuid.UUID]:
        claimed_ids: list[uuid.UUID] = []
        with SessionFactory() as session:
            while True:
                job = JobService.claim_next_job(session, worker_id=worker_name)
                if job is None:
                    break
                claimed_ids.append(job.id)
                JobService.mark_completed(session, job.id)
        return claimed_ids

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(worker_consume, ["worker-a", "worker-b", "worker-c"]))

    all_claimed = [jid for batch in results for jid in batch]
    assert len(all_claimed) == total_jobs
    assert set(all_claimed) == expected_ids
