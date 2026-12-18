"""Phase 1B tests for secure upload inspection, immutable raw storage, and version staging."""

import io
import json
import stat
import uuid

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.job_models import JobStatus, JobType, ProcessingJob
from app.core.storage import StorageService
from app.modules.repository.models import Dataset, DatasetVersion

CSV_CONTENT = b"patient_id,age,outcome\nP-001,54,1\nP-002,67,0\n"
METADATA = {
    "title": "Uploaded Cohort",
    "description": "De-identified cohort used for ingestion testing.",
    "medical_domain": "general",
}


def _upload(client: TestClient, headers: dict[str, str], **overrides):
    data = {"metadata_json": json.dumps({**METADATA, **overrides.pop("metadata", {})})}
    data.update(overrides)
    return client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data=data,
        files={"file": ("cohort_upload.csv", CSV_CONTENT, "text/csv")},
    )


def _xlsx_bytes(sheet_headers: dict[str, list[str]]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, headers in sheet_headers.items():
        sheet = workbook.create_sheet(name)
        sheet.append(headers)
        sheet.append(["value-a", 1, 2])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def test_inspect_csv_and_excel_headers_without_cell_values(
    upload_client: TestClient, registered_user
) -> None:
    _email, headers, _user_id = registered_user

    csv_response = upload_client.post(
        "/api/v1/datasets/uploads/inspect",
        headers=headers,
        files={"file": ("cohort.csv", CSV_CONTENT, "text/csv")},
    )
    assert csv_response.status_code == 200
    data = csv_response.json()["data"]
    assert data["file_format"] == "csv"
    assert data["headers"] == ["patient_id", "age", "outcome"]
    assert data["column_count"] == 3
    assert data["sheet_names"] == []
    assert "P-001" not in csv_response.text

    workbook = _xlsx_bytes(
        {"Demographics": ["patient_id", "age"], "Labs": ["patient_id", "lab_value"]}
    )
    excel_response = upload_client.post(
        "/api/v1/datasets/uploads/inspect",
        headers=headers,
        data={"sheet_name": "Labs"},
        files={"file": ("labs.xlsx", workbook, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert excel_response.status_code == 200
    excel_data = excel_response.json()["data"]
    assert excel_data["file_format"] == "xlsx"
    assert excel_data["sheet_names"] == ["Demographics", "Labs"]
    assert excel_data["default_sheet"] == "Demographics"
    assert excel_data["sheet_name"] == "Labs"
    assert excel_data["headers"] == ["patient_id", "lab_value"]
    assert "value-a" not in excel_response.text


def test_unsupported_extension_is_rejected_before_storage(
    upload_client: TestClient, registered_user, db_session: Session
) -> None:
    _email, headers, _user_id = registered_user
    response = upload_client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={"metadata_json": json.dumps(METADATA)},
        files={"file": ("malware.exe", b"MZ\x00\x00", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsupported_file_format"
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 0


def test_upload_creates_immutable_raw_artifact_version_and_job(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
) -> None:
    _email, headers, _user_id = registered_user
    response = _upload(upload_client, headers)
    assert response.status_code == 202, response.text
    accepted = response.json()["data"]
    assert accepted["status"] == "queued"

    version = db_session.get(DatasetVersion, uuid.UUID(accepted["version_id"]))
    assert version is not None
    assert version.version_number == 1
    assert version.version_tag == "v1-raw"
    assert version.original_filename == "cohort_upload.csv"
    assert version.file_format == "csv"
    assert version.column_count == 3
    assert version.file_size_bytes == len(CSV_CONTENT)
    assert len(version.sha256_checksum) == 64
    assert version.raw_storage_uri is not None

    raw_path = tmp_storage.verify_integrity(version.raw_storage_uri, version.sha256_checksum)
    assert raw_path.read_bytes() == CSV_CONTENT
    assert not raw_path.stat().st_mode & stat.S_IWRITE
    assert list((tmp_storage.root / "tmp").glob("*")) == []

    job = db_session.get(ProcessingJob, uuid.UUID(accepted["job_id"]))
    assert job is not None
    assert job.job_type == JobType.INGEST_PROFILE.value
    assert job.status == JobStatus.QUEUED.value
    assert job.max_retries == 1

    dataset = db_session.get(Dataset, uuid.UUID(accepted["dataset_id"]))
    assert dataset is not None
    assert dataset.latest_version_id == version.id


def test_failed_validation_rolls_back_rows_and_removes_raw_artifact(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
) -> None:
    _email, headers, _user_id = registered_user
    response = upload_client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={"metadata_json": json.dumps(METADATA)},
        files={"file": ("broken.csv", b"\xff\xfe\x00not-a-csv", "text/csv")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_encoding"
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 0
    assert db_session.scalar(select(func.count()).select_from(DatasetVersion)) == 0
    assert db_session.scalar(select(func.count()).select_from(ProcessingJob)) == 0

    raw_root = tmp_storage.root / "raw"
    if raw_root.exists():
        assert not any(path.is_file() for path in raw_root.rglob("*"))
    assert list((tmp_storage.root / "tmp").glob("*")) == []

    missing_sheet = upload_client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={
            "metadata_json": json.dumps(METADATA),
            "sheet_name": "DoesNotExist",
        },
        files={"file": ("book.xlsx", _xlsx_bytes({"Sheet1": ["a", "b"]}), "application/octet-stream")},
    )
    assert missing_sheet.status_code == 422
    assert missing_sheet.json()["error"]["code"] == "sheet_not_found"
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 0


def test_upload_size_limit_cleans_up_partial_file(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
    monkeypatch,
) -> None:
    _email, headers, _user_id = registered_user
    monkeypatch.setattr(get_settings(), "max_upload_size_mb", 0)
    response = _upload(upload_client, headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "upload_size_exceeded"
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 0
    assert list((tmp_storage.root / "tmp").glob("*")) == []


def test_new_raw_version_increments_and_respects_editor_acl(
    upload_client: TestClient,
    registered_user,
    second_user,
    db_session: Session,
) -> None:
    _owner_email, owner_headers, _owner_id = registered_user
    peer_email, peer_headers, _peer_id = second_user
    first = _upload(upload_client, owner_headers, title="First Version Dataset")
    assert first.status_code == 202
    dataset_id = first.json()["data"]["dataset_id"]

    denied = upload_client.post(
        f"/api/v1/datasets/{dataset_id}/versions",
        headers=peer_headers,
        data={},
        files={"file": ("second.csv", CSV_CONTENT, "text/csv")},
    )
    assert denied.status_code == 403

    grant = upload_client.post(
        f"/api/v1/datasets/{dataset_id}/permissions",
        headers=owner_headers,
        json={"user_email": peer_email, "permission": "editor"},
    )
    assert grant.status_code == 201

    second = upload_client.post(
        f"/api/v1/datasets/{dataset_id}/versions",
        headers=peer_headers,
        data={"header_row": "0"},
        files={"file": ("second.csv", CSV_CONTENT, "text/csv")},
    )
    assert second.status_code == 202, second.text
    versions = db_session.scalars(
        select(DatasetVersion).where(DatasetVersion.dataset_id == uuid.UUID(dataset_id))
    ).all()
    assert {version.version_number for version in versions} == {1, 2}
    assert any(version.version_tag == "v2-raw" for version in versions)
    dataset = db_session.get(Dataset, uuid.UUID(dataset_id))
    assert dataset is not None
    assert dataset.latest_version_id == uuid.UUID(second.json()["data"]["version_id"])


def test_excel_sheet_selection_is_persisted_on_version(
    upload_client: TestClient, registered_user, db_session: Session
) -> None:
    _email, headers, _user_id = registered_user
    workbook = _xlsx_bytes({"Demographics": ["id", "age"], "Labs": ["id", "lab_value"]})
    response = upload_client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={
            "metadata_json": json.dumps({**METADATA, "title": "Excel Sheet Dataset"}),
            "sheet_name": "Labs",
        },
        files={"file": ("sheet_selection.xlsx", workbook, "application/octet-stream")},
    )
    assert response.status_code == 202, response.text
    version = db_session.get(
        DatasetVersion, uuid.UUID(response.json()["data"]["version_id"])
    )
    assert version is not None
    assert version.sheet_name == "Labs"
    assert version.file_format == "xlsx"
    assert version.column_count == 2


def test_path_traversal_filename_is_sanitized(
    upload_client: TestClient, registered_user, db_session: Session
) -> None:
    _email, headers, _user_id = registered_user
    response = upload_client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={"metadata_json": json.dumps(METADATA)},
        files={"file": ("../../../evil.csv", CSV_CONTENT, "text/csv")},
    )
    assert response.status_code == 202, response.text
    version = db_session.get(
        DatasetVersion, uuid.UUID(response.json()["data"]["version_id"])
    )
    assert version is not None
    assert version.original_filename == "evil.csv"
    assert version.raw_storage_uri is not None
    assert version.raw_storage_uri.startswith("raw/")
    assert ".." not in version.raw_storage_uri
