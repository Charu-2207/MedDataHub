"""Phase 1C tests for dynamic profiling, safe previews, sheet selection, and Parquet caches."""

import hashlib
import io
import json
import uuid

import pandas as pd
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.core.storage import StorageService
from app.modules.repository import profiling
from app.modules.repository.models import DatasetVersion

CSV_CONTENT = (
    b"patient_id,age,clinical_note\n"
    b"P-001,54,=SUM(A1:A2)\n"
    b"P-002,67,routine follow-up\n"
    b"P-003,,review\n"
)
METADATA = {
    "title": "Profiling Cohort",
    "description": "De-identified cohort used for profiling tests.",
    "medical_domain": "general",
}


def _stage_csv(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={"metadata_json": json.dumps(METADATA)},
        files={"file": ("profiling.csv", CSV_CONTENT, "text/csv")},
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _complete_profiling(db: Session, storage: StorageService, version_id: uuid.UUID) -> DatasetVersion:
    version = db.get(DatasetVersion, version_id)
    assert version is not None
    assert version.raw_storage_uri is not None
    raw_path = storage.verify_integrity(version.raw_storage_uri, version.sha256_checksum)
    frame = profiling.load_dataframe(
        raw_path, version.file_format, version.sheet_name, version.header_row
    )
    profiling.persist_profiles(db, version, profiling.profile_dataframe(frame))
    version.parquet_cache_uri = profiling.write_parquet_cache(
        storage, version.dataset_id, version.id, frame
    )
    version.row_count = len(frame)
    version.column_count = len(frame.columns)
    db.commit()
    db.refresh(version)
    return version


def _xlsx_bytes() -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    demographics = workbook.create_sheet("Demographics")
    demographics.append(["patient_id", "age"])
    demographics.append(["P-1", 30])
    labs = workbook.create_sheet("Labs")
    labs.append(["patient_id", "lab_value"])
    labs.append(["P-1", 7.2])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def test_dynamic_profiling_infers_types_roles_and_aggregate_stats() -> None:
    frame = pd.DataFrame(
        {
            "patient_id": ["P1", "P2", None],
            "age": pd.array([54, 67, None], dtype="Int64"),
            "sex": ["F", "M", "F"],
            "visit_date": pd.to_datetime(["2024-01-01", "2024-02-01", None]),
            "lab_value": [3.5, None, 7.1],
            "clinical_note": ["alpha", "beta", "gamma"],
        }
    )
    profiles = profiling.profile_dataframe(frame)
    by_name = {item["original_name"]: item for item in profiles}

    assert by_name["patient_id"]["semantic_role"] == "identifier"
    assert by_name["age"]["inferred_dtype"] == "integer"
    assert by_name["age"]["semantic_role"] == "age"
    assert by_name["sex"]["semantic_role"] == "sex"
    assert by_name["visit_date"]["inferred_dtype"] == "datetime"
    assert by_name["visit_date"]["semantic_role"] == "date"
    assert by_name["lab_value"]["semantic_role"] == "measurement"
    assert by_name["clinical_note"]["semantic_role"] == "free_text"
    assert by_name["age"]["null_count"] == 1
    assert round(by_name["age"]["null_percentage"], 1) == 33.3
    assert by_name["age"]["summary_stats"]["min"] == 54.0
    assert by_name["age"]["summary_stats"]["max"] == 67.0
    assert "alpha" not in json.dumps(by_name["clinical_note"]["summary_stats"])
    assert "P1" not in json.dumps(by_name["patient_id"]["summary_stats"])


def test_preview_sanitizes_formulas_bounds_cells_and_paginates() -> None:
    frame = pd.DataFrame(
        {
            "note": ["=SUM(A1:A2)", "x" * 700, None],
            "age": [54, 67, 81],
        }
    )
    preview = profiling.build_preview(
        frame,
        list(frame.columns),
        dataset_id=uuid.uuid4(),
        version_id=uuid.uuid4(),
        offset=0,
        limit=2,
        source="raw",
    )
    assert preview.rows[0][0] == "'=SUM(A1:A2)"
    assert len(preview.rows[1][0]) == 513
    assert preview.rows[1][0].endswith("…")
    assert preview.total_rows == 3
    assert preview.truncated is True

    second_page = profiling.build_preview(
        frame,
        list(frame.columns),
        dataset_id=uuid.uuid4(),
        version_id=uuid.uuid4(),
        offset=2,
        limit=2,
        source="raw",
    )
    assert second_page.rows == [[None, "81"]]
    assert second_page.truncated is False


def test_preview_endpoint_uses_parquet_cache_and_enforces_acl(
    upload_client: TestClient,
    registered_user,
    second_user,
    tmp_storage: StorageService,
    db_session: Session,
) -> None:
    _owner_email, owner_headers, _owner_id = registered_user
    peer_email, peer_headers, _peer_id = second_user
    staged = _stage_csv(upload_client, owner_headers)
    version = _complete_profiling(
        db_session, tmp_storage, uuid.UUID(staged["version_id"])
    )
    assert version.parquet_cache_uri is not None
    assert (tmp_storage.root / version.parquet_cache_uri).is_file()

    preview = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/preview",
        headers=owner_headers,
        params={"limit": 2},
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["source"] == "parquet_cache"
    assert data["columns"] == ["patient_id", "age", "clinical_note"]
    assert data["rows"][0][2] == "'=SUM(A1:A2)"
    assert data["total_rows"] == 3
    assert data["truncated"] is True
    assert "=SUM(A1:A2)" not in preview.text.replace("'=SUM(A1:A2)", "")

    stranger = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/preview",
        headers=peer_headers,
    )
    assert stranger.status_code == 403

    grant = upload_client.post(
        f"/api/v1/datasets/{staged['dataset_id']}/permissions",
        headers=owner_headers,
        json={"user_email": peer_email, "permission": "viewer"},
    )
    assert grant.status_code == 201
    viewer_preview = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/preview",
        headers=peer_headers,
        params={"offset": 2, "limit": 100},
    )
    assert viewer_preview.status_code == 200
    assert viewer_preview.json()["data"]["rows"][0][0] == "P-003"

    capped = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/preview",
        headers=owner_headers,
        params={"limit": 1000},
    )
    assert capped.status_code == 200
    assert capped.json()["data"]["limit"] == 100


def test_excel_preview_uses_the_selected_sheet(
    upload_client: TestClient,
    registered_user,
    tmp_storage: StorageService,
    db_session: Session,
) -> None:
    _email, headers, _user_id = registered_user
    response = upload_client.post(
        "/api/v1/datasets/uploads",
        headers=headers,
        data={
            "metadata_json": json.dumps({**METADATA, "title": "Excel Preview Dataset"}),
            "sheet_name": "Labs",
        },
        files={"file": ("preview.xlsx", _xlsx_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 202, response.text
    staged = response.json()["data"]
    version = _complete_profiling(db_session, tmp_storage, uuid.UUID(staged["version_id"]))

    preview = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/preview",
        headers=headers,
    )
    assert preview.status_code == 200
    assert preview.json()["data"]["columns"] == ["patient_id", "lab_value"]
    assert version.sheet_name == "Labs"


def test_download_returns_the_original_with_verified_checksum(
    upload_client: TestClient,
    registered_user,
    second_user,
    tmp_storage: StorageService,
    db_session: Session,
) -> None:
    _email, headers, _user_id = registered_user
    _peer_email, peer_headers, _peer_id = second_user
    staged = _stage_csv(upload_client, headers)
    version = db_session.get(DatasetVersion, uuid.UUID(staged["version_id"]))
    assert version is not None

    denied = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/download",
        headers=peer_headers,
    )
    assert denied.status_code == 403

    response = upload_client.get(
        f"/api/v1/datasets/{staged['dataset_id']}/versions/{staged['version_id']}/download",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.content == CSV_CONTENT
    assert hashlib.sha256(response.content).hexdigest() == version.sha256_checksum
    assert version.raw_storage_uri is not None
    assert tmp_storage.verify_integrity(
        version.raw_storage_uri, version.sha256_checksum
    ).read_bytes() == CSV_CONTENT
