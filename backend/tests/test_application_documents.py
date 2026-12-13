import hashlib
import sqlite3
import time

from uuid import uuid4

import pytest

from aegis.storage.database import connect
from aegis.storage.migrations import initialize_database
from aegis.storage import application_documents as documents
from aegis.storage import workspaces
from aegis.storage.career import CareerConflict, CareerNotFound
from aegis.schemas.workspaces import WorkspaceRecord


@pytest.fixture
def document_database(tmp_path):
    path = tmp_path / "documents.sqlite3"

    initialize_database(path)

    resume_id = str(uuid4())
    now = int(time.time())
    original = b"Synthetic original resume."

    with connect(path) as connection:
        for owner in (1,):
            connection.execute("""
                INSERT INTO users (
                    id, username, password_hash,
                    created_at, is_active
                )
                VALUES (?, ?, ?, ?, 1)
            """, (
                owner,
                f"fixture-{owner}",
                "synthetic-fixture",
                now,
            ))

        connection.execute("""
            INSERT INTO resume_versions (
                id, user_id, title, media_type,
                document, size_bytes, sha256,
                extracted_text, is_active,
                revision, created_at, updated_at
            )
            VALUES (
                ?, 1, 'Original fixture', 'text/plain',
                ?, ?, ?, ?, 1, 1, ?, ?
            )
        """, (
            resume_id,
            original,
            len(original),
            hashlib.sha256(original).hexdigest(),
            original.decode(),
            now, now,
        ))

    applications = [
        workspaces.create_record(
            owner,
            "jobs",
            WorkspaceRecord(
                title=f"Synthetic application {index}",
                status="saved",
            ),
            path,
        )["id"]
        for index, owner in enumerate((1, 1))
    ]

    return path, resume_id, applications, original


def create(fixture, index=0, content="Tailored fixture",
           **changes):
    path, resume_id, applications, _ = fixture

    arguments = {
        "kind": "tailored_resume",
        "title": "Tailored resume",
        "content": content,
        "source_resume_id": resume_id,
        "expected_resume_revision": 1,
        "expected_profile_revision": 0,
        "expected_application_revision": 1,
        "generation_version": "fixture-v1",
        "path": path,
    }

    arguments.update(changes)

    return documents.create_document(
        1, applications[index], **arguments,
    )


def test_per_application_document_versions(document_database):
    path, resume_id, applications, original = document_database

    first = create(document_database)
    revised = create(document_database, content="Revised fixture")

    second = create(
        document_database, index=1,
        content="Different job-specific fixture",
    )

    letter = create(
        document_database,
        kind="cover_letter",
        title="Cover letter fixture",
    )

    assert first["version"] == 1
    assert revised["version"] == 2
    assert second["version"] == 1
    assert letter["version"] == 1

    assert first["id"] != second["id"]
    assert first["sha256"] != revised["sha256"]

    assert documents.get_document(
        1, applications[0], first["id"], path,
    )["content"] == "Tailored fixture"

    metadata = documents.list_documents(
        1, applications[0], path,
    )

    assert len(metadata) == 3
    assert all("content" not in item for item in metadata)

    with connect(path) as connection:
        assert connection.execute("""
            SELECT document FROM resume_versions
            WHERE id = ?
        """, (resume_id,)).fetchone()[0] == original

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_document_owner_isolation(document_database):
    path, _, applications, _ = document_database

    document = create(document_database)

    with pytest.raises(CareerNotFound):
        documents.get_document(
            2, applications[0], document["id"], path,
        )

    with pytest.raises(CareerNotFound):
        documents.get_document(
            1, applications[1], document["id"], path,
        )

    with pytest.raises(CareerNotFound):
        documents.list_documents(
            2, applications[0], path,
        )

    with pytest.raises(CareerNotFound):
        documents.create_document(
            2,
            applications[0],
            kind="tailored_resume",
            title="Unauthorized fixture",
            content="Unauthorized fixture",
            source_resume_id=document["source_resume_id"],
            expected_resume_revision=1,
            expected_profile_revision=0,
            expected_application_revision=1,
            generation_version="fixture-v1",
            path=path,
        )


@pytest.mark.parametrize("field,value", [
    ("expected_resume_revision", 2),
    ("expected_profile_revision", 1),
    ("expected_application_revision", 2),
])
def test_stale_document_sources(
    document_database, field, value,
):
    with pytest.raises(CareerConflict):
        create(document_database, **{field: value})


def test_document_content_immutable(document_database):
    path, _, _, _ = document_database

    document = create(document_database)

    with pytest.raises(sqlite3.IntegrityError):
        with connect(path) as connection:
            connection.execute("""
                UPDATE application_documents
                SET title = 'Unauthorized overwrite'
                WHERE id = ?
            """, (document["id"],))


def test_document_survives_original_resume_removal(
    document_database,
):
    path, resume_id, applications, _ = document_database

    document = create(document_database)

    # Isolated test database only.
    with connect(path) as connection:
        connection.execute("""
            DELETE FROM resume_versions
            WHERE user_id = 1 AND id = ?
        """, (resume_id,))

    restored = documents.get_document(
        1, applications[0], document["id"], path,
    )

    assert restored == document


def test_document_capacity(document_database, monkeypatch):
    monkeypatch.setattr(documents, "MAX_VERSIONS", 1)

    create(document_database)

    with pytest.raises(CareerConflict):
        create(document_database, content="Another version")

    assert create(
        document_database, index=1,
    )["version"] == 1


def test_document_application_deletion(document_database):
    path, _, applications, _ = document_database

    create(document_database)
    independent = create(document_database, index=1)

    workspaces.delete_record(
        1, "jobs", applications[0], 1, path,
    )

    with pytest.raises(CareerNotFound):
        documents.list_documents(
            1, applications[0], path,
        )

    assert documents.get_document(
        1, applications[1], independent["id"], path,
    ) == independent

    with connect(path) as connection:
        assert connection.execute("""
            SELECT COUNT(*) FROM application_documents
        """).fetchone()[0] == 1

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()



def test_document_isolated_database(
    document_database, tmp_path,
):
    path, _, applications, _ = document_database

    document = create(document_database)

    guest_path = tmp_path / "isolated-guest.sqlite3"

    initialize_database(guest_path)

    with connect(guest_path) as connection:
        connection.execute("""
            INSERT INTO users (
                id, username, password_hash,
                created_at, is_active
            )
            VALUES (
                1, 'isolated-guest',
                'synthetic-fixture', ?, 1
            )
        """, (int(time.time()),))

    guest_application = workspaces.create_record(
        1,
        "jobs",
        WorkspaceRecord(
            title="Guest application fixture",
            status="saved",
        ),
        guest_path,
    )

    assert documents.list_documents(
        1, guest_application["id"], guest_path,
    ) == []

    with pytest.raises(CareerNotFound):
        documents.get_document(
            1, applications[0],
            document["id"], guest_path,
        )

    with pytest.raises(CareerNotFound):
        documents.get_document(
            1, guest_application["id"],
            document["id"], guest_path,
        )

    assert documents.get_document(
        1, applications[0], document["id"], path,
    ) == document


def test_single_user_database_constraint(
    document_database,
):
    path, _, _, _ = document_database

    with pytest.raises(sqlite3.IntegrityError):
        with connect(path) as connection:
            connection.execute("""
                INSERT INTO users (
                    id, username, password_hash,
                    created_at, is_active
                )
                VALUES (
                    2, 'invalid-second-user',
                    'synthetic-fixture', ?, 1
                )
            """, (int(time.time()),))



def test_document_context_uses_single_master(document_database):
    path, resume_id, applications, original = document_database

    first = create(document_database)
    second = create(document_database, index=1)

    for index, document in enumerate((first, second)):
        context = documents.document_context(
            1, applications[index], path,
        )

        assert context["master_resume"]["id"] == resume_id
        assert len(context["documents"]) == 1
        assert context["documents"][0]["id"] == document["id"]
        assert "content" not in context["documents"][0]
        assert "document" not in context["master_resume"]

    with connect(path) as connection:
        assert connection.execute("""
            SELECT COUNT(*) FROM resume_versions
        """).fetchone()[0] == 1

        assert connection.execute("""
            SELECT document FROM resume_versions
            WHERE id = ?
        """, (resume_id,)).fetchone()[0] == original


def test_document_permission_rechecked_before_insert(
    document_database,
):
    path, _, applications, _ = document_database

    def denied():
        raise PermissionError("Synthetic revoked permission")

    with pytest.raises(PermissionError):
        create(document_database, before_write=denied)

    assert documents.list_documents(
        1, applications[0], path,
    ) == []


def test_document_context_without_master(document_database):
    path, resume_id, applications, _ = document_database

    saved = create(document_database)

    with connect(path) as connection:
        connection.execute("""
            DELETE FROM resume_versions
            WHERE user_id = 1 AND id = ?
        """, (resume_id,))

    context = documents.document_context(
        1, applications[0], path,
    )

    assert context["master_resume"] is None
    assert context["documents"][0]["id"] == saved["id"]


def test_document_context_wrong_owner(document_database):
    path, _, applications, _ = document_database

    with pytest.raises(CareerNotFound):
        documents.document_context(
            2, applications[0], path,
        )


def test_document_api_requires_authentication(monkeypatch):
    from fastapi.testclient import TestClient
    from aegis.main import app

    # Match the existing public Career authentication tests.
    # Synthetic test credential only.
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")
    monkeypatch.setenv("AEGIS_GATEWAY_TOKEN", "a" * 64)

    identifier = str(uuid4())

    endpoints = (
        (
            "GET",
            "/api/v1/career/application-documents"
            "?application_id=" + identifier,
        ),
        (
            "GET",
            "/api/v1/career/application-document"
            "?application_id=" + identifier
            + "&id=" + identifier,
        ),
        (
            "POST",
            "/api/v1/career/application-documents",
        ),
    )

    with TestClient(app) as client:
        for method, endpoint in endpoints:
            assert client.request(
                method, endpoint,
            ).status_code == 403

            assert client.request(
                method,
                endpoint,
                headers={
                    "x-aegis-gateway-token": "a" * 64,
                },
            ).status_code == 401



def test_authenticated_document_round_trip(
    document_database, monkeypatch,
):
    from fastapi.testclient import TestClient

    from aegis.main import app
    from aegis.api import auth
    from aegis.security.authentication import (
        AuthenticationService,
    )
    from aegis.security.sessions import SessionManager

    path, resume_id, applications, original = (
        document_database
    )

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "private",
    )
    monkeypatch.setenv(
        "AEGIS_PUBLIC_DEMO", "0",
    )
    monkeypatch.setenv(
        "AEGIS_GATEWAY_TOKEN", "a" * 64,
    )

    monkeypatch.setattr(
        auth, "service",
        AuthenticationService(path),
    )

    token = SessionManager(path).create_session(1)

    headers = {
        "Authorization": f"Bearer {token}",
        "X-Aegis-Gateway-Token": "a" * 64,
    }

    application_id = applications[0]

    payload = {
        "application_id": application_id,
        "kind": "tailored_resume",
        "title": "Synthetic tailored resume",
        "content": "  Synthetic & tailored\n\n• Evidence stays in order.\n",
        "source_resume_id": resume_id,
        "expected_resume_revision": 1,
        "expected_profile_revision": 0,
        "expected_application_revision": 1,
    }

    with TestClient(app) as client:
        first = client.post(
            "/api/v1/career/application-documents",
            headers=headers,
            json=payload,
        )

        assert first.status_code == 200

        saved = first.json()
        assert saved["version"] == 1
        assert saved["content"] == payload["content"]

        payload["content"] = "Revised synthetic content"

        second = client.post(
            "/api/v1/career/application-documents",
            headers=headers,
            json=payload,
        )

        assert second.status_code == 200
        assert second.json()["version"] == 2

        listing = client.get(
            "/api/v1/career/application-documents",
            headers=headers,
            params={"application_id": application_id},
        )

        assert listing.status_code == 200

        detail = client.get(
            "/api/v1/career/application-document",
            headers=headers,
            params={
                "application_id": application_id,
                "id": saved["id"],
            },
        )

        assert detail.status_code == 200
        assert detail.json()["content"] == saved["content"]

        wrong_application = client.get(
            "/api/v1/career/application-document",
            headers=headers,
            params={
                "application_id": applications[1],
                "id": saved["id"],
            },
        )

        assert wrong_application.status_code == 404

        SessionManager(path).revoke_session(token)

        denied = client.post(
            "/api/v1/career/application-documents",
            headers=headers,
            json=payload,
        )

        assert denied.status_code == 401

    with connect(path) as connection:
        stored = connection.execute(
            """
            SELECT document, revision
            FROM resume_versions
            WHERE id = ?
            """,
            (resume_id,),
        ).fetchone()

        assert stored["document"] == original
        assert stored["revision"] == 1

        assert connection.execute(
            "SELECT COUNT(*) FROM application_documents"
        ).fetchone()[0] == 2


def test_document_context_loads_only_its_linked_posting(document_database):
    from aegis.schemas.discovery import ManualJobInput
    from aegis.services.job_import import create_manual_job
    from aegis.storage.discovery import save_job

    path, _, applications, _ = document_database
    description = "Qualifications:\nPython and SQL.\n" + "Relevant evidence. " * 500
    job = create_manual_job(
        1, ManualJobInput(
            original_url="https://example.com/jobs/123",
            title="Synthetic Engineer",
            company="Synthetic Employer",
            description=description,
        ), path,
    )["job"]
    application_id = save_job(1, job["id"], path)["application_id"]

    context = documents.document_context(1, application_id, path)
    assert context["job"] == {
        "role": "Synthetic Engineer",
        "company": "Synthetic Employer",
        "description": description.strip(),
    }
    assert len(context["job"]["description"]) > 8000
    assert documents.document_context(
        1, applications[0], path,
    )["job"]["description"] == ""
    with pytest.raises(CareerNotFound):
        documents.document_context(2, application_id, path)


def test_inactive_master_cannot_be_used_to_save(document_database):
    path, resume_id, applications, _ = document_database
    with connect(path) as connection:
        connection.execute(
            "UPDATE resume_versions SET is_active = 0 WHERE id = ?",
            (resume_id,),
        )

    with pytest.raises(CareerConflict):
        create(document_database)

    assert documents.list_documents(1, applications[0], path) == []



def test_submission_readiness_without_resume(
    document_database,
):
    path, _, applications, _ = document_database

    context = documents.document_context(
        1, applications[0], path,
    )

    readiness = context["submission"]

    assert readiness["ready"] is False
    assert readiness["resume"] is None
    assert "tailored_resume_missing" in readiness["blockers"]
    assert "submission_adapter_unavailable" in readiness["blockers"]


def test_submission_readiness_uses_saved_resume(
    document_database,
):
    path, _, applications, _ = document_database

    create(document_database, content="First version")
    latest = create(
        document_database,
        content="Second version",
    )

    result = documents.document_context(
        1, applications[0], path,
    )["submission"]

    assert result["resume"]["id"] == latest["id"]
    assert result["resume"]["version"] == latest["version"]
    assert "content" not in result["resume"]
    assert "tailored_resume_missing" not in result["blockers"]
    assert result["ready"] is False


def test_submission_readiness_emergency_stop(
    document_database, monkeypatch,
):
    path, _, applications, _ = document_database

    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    result = documents.document_context(
        1, applications[0], path,
    )["submission"]

    assert "emergency_stop" in result["blockers"]
    assert result["ready"] is False


def test_submission_readiness_changed_application(
    document_database,
):
    path, _, applications, _ = document_database

    create(document_database)

    with connect(path) as connection:
        connection.execute("""
            UPDATE workspace_records
            SET revision = revision + 1
            WHERE id = ?
        """, (applications[0],))

    result = documents.document_context(
        1, applications[0], path,
    )["submission"]

    assert "application_changed" in result["blockers"]
    assert result["ready"] is False
