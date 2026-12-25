import sqlite3

import pytest

from aegis.storage import submission_approvals as approvals


def test_submission_schema():
    connection = sqlite3.connect(":memory:")

    try:
        approvals.install_schema(connection)

        names = {
            row[0]
            for row in connection.execute("""
                SELECT name FROM sqlite_master
                WHERE type IN ('table', 'index')
            """)
        }

        assert "submission_approvals" in names
        assert "submission_single_attempt" in names
        assert "submission_daily_lookup" in names

    finally:
        connection.close()


def test_guest_cannot_submit():
    with pytest.raises(approvals.SubmissionDenied):
        approvals.check_owner(
            2,
            None,
            lambda: None,
        )


def test_emergency_stop(monkeypatch):
    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    with pytest.raises(approvals.SubmissionDenied):
        approvals.check_owner(
            1,
            None,
            lambda: None,
        )


def test_unregistered_adapter_is_denied(monkeypatch):
    monkeypatch.setattr(
        approvals,
        "check_owner",
        lambda *args: None,
    )

    from uuid import uuid4

    with pytest.raises(
        approvals.SubmissionDenied,
        match="adapter unavailable",
    ):
        approvals.approve_submission(
            1,
            str(uuid4()),
            str(uuid4()),
            adapter="unregistered",
            destination="https://example.com/jobs/123",
            reauthorize=lambda: None,
        )


def test_invalid_daily_limit(monkeypatch):
    monkeypatch.setattr(
        approvals,
        "check_owner",
        lambda *args: None,
    )

    from uuid import uuid4

    for limit in (0, -1, 21, True):
        with pytest.raises(
            approvals.SubmissionDenied,
            match="Invalid application limit",
        ):
            approvals.claim_submission(
                1,
                str(uuid4()),
                daily_limit=limit,
                reauthorize=lambda: None,
            )



@pytest.fixture
def lifecycle_environment(
    authenticated_environment,
    monkeypatch,
):
    import hashlib
    import time
    from uuid import uuid4

    from aegis.storage.database import connect
    from aegis.storage import workspaces
    from aegis.storage import application_documents
    from aegis.schemas.workspaces import WorkspaceRecord

    _, _, token, path, now = authenticated_environment

    for name in (
        "AEGIS_RUNTIME_MODE",
        "AEGIS_PUBLIC_DEMO",
        "AEGIS_DEMO_MODE",
        "AEGIS_EMERGENCY_STOP",
    ):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setenv(
        "AEGIS_INTEGRATIONS_ENABLED", "1"
    )

    monkeypatch.setattr(
        approvals.time, "time", lambda: now[0],
    )

    url = "https://example.com/jobs/123"

    monkeypatch.setitem(
        approvals.REGISTERED_ADAPTERS,
        "fixture",
        lambda value: value == url,
    )

    resume_id = str(uuid4())
    original = b"Synthetic master resume"

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        connection.execute("""
            INSERT INTO resume_versions (
                id, user_id, title, media_type,
                document, size_bytes, sha256,
                extracted_text, is_active,
                revision, created_at, updated_at
            )
            VALUES (
                ?, 1, 'Fixture resume', 'text/plain',
                ?, ?, ?, ?, 1, 1, ?, ?
            )
        """, (
            resume_id,
            original,
            len(original),
            hashlib.sha256(original).hexdigest(),
            original.decode(),
            int(time.time()),
            int(time.time()),
        ))

    application = workspaces.create_record(
        1,
        "jobs",
        WorkspaceRecord(
            title="Fixture application",
            status="saved",
            reference=url,
        ),
        path,
    )

    document = application_documents.create_document(
        1,
        application["id"],
        kind="tailored_resume",
        title="Fixture tailored resume",
        content="Synthetic tailored resume",
        source_resume_id=resume_id,
        expected_resume_revision=1,
        expected_profile_revision=0,
        expected_application_revision=1,
        generation_version="fixture-v1",
        path=path,
    )

    return (
        path, token, application["id"],
        document["id"], url, now,
    )


def approve_fixture(environment, **changes):
    path, token, app_id, doc_id, url, _ = environment

    arguments = {
        "adapter": "fixture",
        "destination": url,
        "path": path,
    }

    arguments.update(changes)

    return approvals.create_approval(
        1, token, app_id, doc_id, **arguments,
    )


def test_approval_single_use(lifecycle_environment):
    path, token, _, doc_id, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment
    )

    grant = approvals.claim_approval(
        1, token, approval_id, path=path,
    )

    assert grant["document_id"] == doc_id

    with pytest.raises(approvals.SubmissionDenied):
        approvals.claim_approval(
            1, token, approval_id, path=path,
        )

    with pytest.raises(approvals.SubmissionDenied):
        approve_fixture(lifecycle_environment)


def test_approval_revocation(lifecycle_environment):
    path, token, _, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment
    )

    assert approvals.revoke_approval(
        1, token, approval_id, path=path,
    )

    with pytest.raises(approvals.SubmissionDenied):
        approvals.claim_approval(
            1, token, approval_id, path=path,
        )


def test_approval_expiration(lifecycle_environment):
    path, token, _, _, _, now = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment,
        expires_in=1,
    )

    now[0] += 2

    with pytest.raises(approvals.SubmissionDenied):
        approvals.claim_approval(
            1, token, approval_id, path=path,
        )


def test_application_revision_binding(
    lifecycle_environment,
):
    from aegis.storage.database import connect

    path, token, app_id, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment
    )

    with connect(path) as connection:
        connection.execute("""
            UPDATE workspace_records
            SET revision = revision + 1
            WHERE id = ?
        """, (app_id,))

    with pytest.raises(
        approvals.SubmissionDenied,
        match="changed after approval",
    ):
        approvals.claim_approval(
            1, token, approval_id, path=path,
        )


def test_replacement_revokes_old_approval(
    lifecycle_environment,
):
    path, token, _, _, _, _ = lifecycle_environment

    first = approve_fixture(lifecycle_environment)
    second = approve_fixture(lifecycle_environment)

    assert first != second

    with pytest.raises(approvals.SubmissionDenied):
        approvals.claim_approval(
            1, token, first, path=path,
        )

    assert approvals.claim_approval(
        1, token, second, path=path,
    )


def test_uncertain_blocks_retries(lifecycle_environment):
    path, token, _, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment
    )

    approvals.claim_approval(
        1, token, approval_id, path=path,
    )

    assert approvals.mark_uncertain(
        1, token, approval_id, path=path,
    )

    with pytest.raises(approvals.SubmissionDenied):
        approve_fixture(lifecycle_environment)


def test_emergency_stop_after_approval(
    lifecycle_environment, monkeypatch,
):
    path, token, _, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment
    )

    monkeypatch.setenv(
        "AEGIS_EMERGENCY_STOP", "1"
    )

    with pytest.raises(approvals.SubmissionDenied):
        approvals.claim_approval(
            1, token, approval_id, path=path,
        )


def test_invalid_session_cannot_claim(
    lifecycle_environment,
):
    path, _, _, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment
    )

    with pytest.raises(approvals.SubmissionDenied):
        approvals.claim_approval(
            1, "invalid", approval_id, path=path,
        )


def test_destination_mismatch(lifecycle_environment):
    with pytest.raises(approvals.SubmissionDenied):
        approve_fixture(
            lifecycle_environment,
            destination="https://example.com/other",
        )



def test_submission_history_cannot_be_deleted(
    lifecycle_environment,
):
    from aegis.storage.database import connect

    path, token, _, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment,
    )

    approvals.claim_approval(
        1, token, approval_id, path=path,
    )

    with pytest.raises(sqlite3.IntegrityError):
        with connect(path) as connection:
            connection.execute("""
                DELETE FROM submission_approvals
                WHERE id = ?
            """, (approval_id,))


def test_claimed_approval_cannot_be_reopened(
    lifecycle_environment,
):
    from aegis.storage.database import connect

    path, token, _, _, _, _ = lifecycle_environment

    approval_id = approve_fixture(
        lifecycle_environment,
    )

    approvals.claim_approval(
        1, token, approval_id, path=path,
    )

    with pytest.raises(sqlite3.IntegrityError):
        with connect(path) as connection:
            connection.execute("""
                UPDATE submission_approvals
                SET state = 'approved'
                WHERE id = ?
            """, (approval_id,))


def test_submission_schema_installed_by_migration(
    authenticated_environment,
):
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    with connect(path) as connection:
        assert connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0] == 17

        assert connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'submission_approvals'
        """).fetchone() is not None

        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
