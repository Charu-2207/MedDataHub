"""Phase 1A tests for repository CRUD, metadata, archival, versions, ACLs, and roles."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.repository.models import (
    ColumnProfile,
    Dataset,
    DatasetVersion,
    OriginType,
)

METADATA = {
    "title": "Cardiac Cohort 2024",
    "description": "De-identified cardiac cohort for repository testing.",
    "medical_domain": "cardiology",
    "dataset_source": "University Hospital Registry",
    "source_url": "https://example.edu/registry",
    "collection_period": "2020-2024",
    "population_description": "Adult outpatients",
    "country_or_region": "USA",
    "intended_use": "Method development",
    "target_variable": "readmission_30d",
    "prediction_task": "binary_classification",
    "license_restrictions": "Research use only",
    "notes": "Synthetic fixture metadata.",
}


def _create_dataset(client: TestClient, headers: dict[str, str], **overrides) -> dict:
    payload = {**METADATA, **overrides}
    response = client.post("/api/v1/datasets", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _add_version(db: Session, dataset_id: uuid.UUID, created_by: uuid.UUID) -> DatasetVersion:
    version = DatasetVersion(
        dataset_id=dataset_id,
        version_number=1,
        version_tag="v1-raw",
        origin_type=OriginType.RAW_UPLOAD.value,
        original_filename="cohort.csv",
        file_format="csv",
        sha256_checksum="b" * 64,
        file_size_bytes=128,
        row_count=10,
        column_count=3,
        created_by=created_by,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def test_create_read_and_validate_dataset_metadata(upload_client: TestClient, db_session: Session) -> None:
    email = f"owner_{uuid.uuid4().hex[:8]}@example.edu"
    registration = upload_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": "Phase 1A Owner"},
    )
    assert registration.status_code == 201
    login = upload_client.post(
        "/api/v1/auth/login", json={"email": email, "password": "SecurePassword123!"}
    )
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

    created = _create_dataset(upload_client, headers)
    assert created["owner_id"] == login.json()["data"]["user"]["id"]
    assert created["title"] == METADATA["title"]
    assert created["description"] == METADATA["description"]
    assert created["medical_domain"] == "cardiology"
    assert created["version_count"] == 0
    assert created["effective_permission"] == "owner"
    assert created["is_archived"] is False

    fetched = upload_client.get(
        f"/api/v1/datasets/{created['id']}", headers=headers
    )
    assert fetched.status_code == 200
    assert fetched.json()["data"]["prediction_task"] == "binary_classification"

    invalid = upload_client.post(
        "/api/v1/datasets",
        headers=headers,
        json={"title": "", "description": "", "medical_domain": ""},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "request_validation_error"
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 1


def test_list_datasets_enforces_visibility_search_and_pagination(
    upload_client: TestClient,
    registered_user,
    second_user,
) -> None:
    _owner_email, owner_headers, _owner_id = registered_user
    _peer_email, peer_headers, _peer_id = second_user
    own = _create_dataset(upload_client, owner_headers, title="Neurology Registry")
    other = _create_dataset(upload_client, peer_headers, title="Oncology Registry")

    owner_list = upload_client.get("/api/v1/datasets", headers=owner_headers)
    assert owner_list.status_code == 200
    assert owner_list.json()["meta"]["total"] == 1
    assert [item["id"] for item in owner_list.json()["data"]] == [own["id"]]

    peer_list = upload_client.get("/api/v1/datasets", headers=peer_headers)
    assert [item["id"] for item in peer_list.json()["data"]] == [other["id"]]

    grant = upload_client.post(
        f"/api/v1/datasets/{own['id']}/permissions",
        headers=owner_headers,
        json={"user_email": _peer_email, "permission": "viewer"},
    )
    assert grant.status_code == 201
    shared = upload_client.get("/api/v1/datasets", headers=peer_headers)
    assert shared.json()["meta"]["total"] == 2
    assert {item["id"] for item in shared.json()["data"]} == {own["id"], other["id"]}

    filtered = upload_client.get(
        "/api/v1/datasets", headers=peer_headers, params={"search": "Neurology"}
    )
    assert [item["id"] for item in filtered.json()["data"]] == [own["id"]]
    domain_filtered = upload_client.get(
        "/api/v1/datasets", headers=peer_headers, params={"medical_domain": "cardiology"}
    )
    assert {item["id"] for item in domain_filtered.json()["data"]} == {own["id"], other["id"]}

    paged = upload_client.get(
        "/api/v1/datasets", headers=peer_headers, params={"limit": 1, "offset": 1}
    )
    assert paged.json()["meta"]["total"] == 2
    assert len(paged.json()["data"]) == 1

    denied = upload_client.get(f"/api/v1/datasets/{other['id']}", headers=owner_headers)
    assert denied.status_code == 403


def test_metadata_update_and_archive_are_non_destructive(
    upload_client: TestClient,
    registered_user,
    second_user,
    db_session: Session,
) -> None:
    _owner_email, owner_headers, _owner_id = registered_user
    _peer_email, peer_headers, _peer_id = second_user
    dataset = _create_dataset(upload_client, owner_headers)

    grant = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/permissions",
        headers=owner_headers,
        json={"user_email": _peer_email, "permission": "editor"},
    )
    assert grant.status_code == 201

    updated = upload_client.patch(
        f"/api/v1/datasets/{dataset['id']}",
        headers=peer_headers,
        json={"notes": "Updated by editor", "country_or_region": "Canada"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["notes"] == "Updated by editor"
    assert updated.json()["data"]["medical_domain"] == "cardiology"

    rejected = upload_client.patch(
        f"/api/v1/datasets/{dataset['id']}",
        headers=peer_headers,
        json={"title": None},
    )
    assert rejected.status_code == 422

    archived = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/archive", headers=owner_headers
    )
    assert archived.status_code == 200
    assert archived.json()["data"]["is_archived"] is True
    assert upload_client.get(f"/api/v1/datasets/{dataset['id']}", headers=peer_headers).status_code == 404
    assert upload_client.get(
        "/api/v1/datasets", headers=peer_headers, params={"include_archived": "true"}
    ).json()["data"][0]["is_archived"] is True
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 1

    editor_archive = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/archive", headers=peer_headers
    )
    assert editor_archive.status_code == 403

    restored = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/unarchive", headers=owner_headers
    )
    assert restored.status_code == 200
    assert restored.json()["data"]["is_archived"] is False
    assert db_session.scalar(select(func.count()).select_from(Dataset)) == 1


def test_version_history_endpoints(
    upload_client: TestClient, registered_user, db_session: Session
) -> None:
    _email, headers, user_id = registered_user
    dataset = _create_dataset(upload_client, headers)
    version = _add_version(db_session, uuid.UUID(dataset["id"]), uuid.UUID(user_id))

    listed = upload_client.get(f"/api/v1/datasets/{dataset['id']}/versions", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["data"]] == [str(version.id)]

    fetched = upload_client.get(
        f"/api/v1/datasets/{dataset['id']}/versions/{version.id}", headers=headers
    )
    assert fetched.status_code == 200
    assert fetched.json()["data"]["version_tag"] == "v1-raw"
    assert fetched.json()["data"]["has_parquet_cache"] is False

    wrong = upload_client.get(
        f"/api/v1/datasets/{dataset['id']}/versions/{uuid.uuid4()}", headers=headers
    )
    assert wrong.status_code == 404
    assert wrong.json()["error"]["code"] == "version_not_found"


def test_permission_grant_update_revoke_and_owner_guards(
    upload_client: TestClient, registered_user, second_user
) -> None:
    owner_email, owner_headers, _owner_id = registered_user
    peer_email, peer_headers, peer_id = second_user
    dataset = _create_dataset(upload_client, owner_headers)

    denied = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/permissions",
        headers=peer_headers,
        json={"user_email": owner_email, "permission": "viewer"},
    )
    assert denied.status_code == 403

    shared = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/permissions",
        headers=owner_headers,
        json={"user_email": peer_email.upper(), "permission": "viewer"},
    )
    assert shared.status_code == 201
    assert shared.json()["data"]["user_email"] == peer_email
    assert shared.json()["data"]["permission"] == "viewer"

    listed = upload_client.get(f"/api/v1/datasets/{dataset['id']}/permissions", headers=owner_headers)
    assert listed.status_code == 200
    assert len(listed.json()["data"]) == 1

    changed = upload_client.patch(
        f"/api/v1/datasets/{dataset['id']}/permissions/{peer_id}",
        headers=owner_headers,
        json={"permission": "editor"},
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["permission"] == "editor"

    revoked = upload_client.delete(
        f"/api/v1/datasets/{dataset['id']}/permissions/{peer_id}", headers=owner_headers
    )
    assert revoked.status_code == 200
    assert upload_client.get(f"/api/v1/datasets/{dataset['id']}", headers=peer_headers).status_code == 403

    self_grant = upload_client.post(
        f"/api/v1/datasets/{dataset['id']}/permissions",
        headers=owner_headers,
        json={"user_email": owner_email, "permission": "editor"},
    )
    assert self_grant.status_code == 422
    assert self_grant.json()["error"]["code"] == "owner_permission"


def test_column_semantic_role_is_editable_without_data_mutation(
    upload_client: TestClient, registered_user, second_user, db_session: Session
) -> None:
    _email, owner_headers, owner_id = registered_user
    _peer_email, peer_headers, _peer_id = second_user
    dataset = _create_dataset(upload_client, owner_headers)
    version = _add_version(db_session, uuid.UUID(dataset["id"]), uuid.UUID(owner_id))
    profile = ColumnProfile(
        version_id=version.id,
        column_index=0,
        original_name="patient_age",
        normalized_name="patient_age",
        inferred_dtype="integer",
        semantic_role="age",
        null_count=0,
        null_percentage=0.0,
        unique_count=3,
        summary_stats={"min": 20, "max": 70},
    )
    db_session.add(profile)
    db_session.commit()
    db_session.refresh(profile)

    columns = upload_client.get(
        f"/api/v1/datasets/{dataset['id']}/columns", headers=owner_headers
    )
    assert columns.status_code == 200
    assert columns.json()["data"][0]["semantic_role"] == "age"

    viewer_denied = upload_client.patch(
        f"/api/v1/datasets/{dataset['id']}/columns/{profile.id}",
        headers=peer_headers,
        json={"semantic_role": "target"},
    )
    assert viewer_denied.status_code == 403

    updated = upload_client.patch(
        f"/api/v1/datasets/{dataset['id']}/columns/{profile.id}",
        headers=owner_headers,
        json={"semantic_role": "feature", "unit": "years"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["semantic_role"] == "feature"
    assert updated.json()["data"]["unit"] == "years"
    assert updated.json()["data"]["summary_stats"] == {"min": 20, "max": 70}

    invalid = upload_client.patch(
        f"/api/v1/datasets/{dataset['id']}/columns/{profile.id}",
        headers=owner_headers,
        json={"semantic_role": "diagnosis"},
    )
    assert invalid.status_code == 422
