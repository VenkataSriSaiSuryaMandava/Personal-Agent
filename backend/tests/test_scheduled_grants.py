"""Durable authorization with real synthetic Owner sessions."""

import time
from uuid import uuid4

import pytest

from aegis.schemas.workspaces import WorkspaceRecord
from aegis.schemas.workflows import WorkflowCreate
from aegis.schemas.scheduled_grants import ScheduleAuthorization
from aegis.security.sessions import SessionManager, hash_token
from aegis.services.agents import scheduled_grants as grants
from aegis.services.agents.permissions import CapabilityDenied
from aegis.storage.database import connect
from aegis.storage.migrations import initialize_database
from aegis.storage.settings import load_settings, save_settings
from aegis.storage import workflows, workspaces


@pytest.fixture
def scheduled(tmp_path, monkeypatch):
    for name, value in {
        "AEGIS_RUNTIME_MODE": "private",
        "AEGIS_PUBLIC_DEMO": "0",
        "AEGIS_DEMO_MODE": "0",
        "AEGIS_EMERGENCY_STOP": "0",
    }.items():
        monkeypatch.setenv(name, value)

    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)

    path = directory / "scheduled.sqlite3"
    initialize_database(path)

    now = int(time.time())

    with connect(path) as db:
        db.execute("""
            INSERT INTO users (
                id, username, password_hash,
                created_at, is_active
            )
            VALUES (1, 'synthetic-owner', 'fixture', ?, 1)
        """, (now,))

    token = SessionManager(path).create_session(1)

    memory = workspaces.create_record(
        1,
        "memory",
        WorkspaceRecord(
            title="Synthetic memory",
            status="active",
            detail="Synthetic detail",
        ),
        path,
    )

    run = workflows.create_workflow(
        1,
        WorkflowCreate(
            workflow_type="memory_context",
            target_id=memory["id"],
            request_key=str(uuid4()),
            expected_revision=memory["revision"],
            scheduled_at=now + 600,
        ),
        path,
    )

    return path, run, memory, now, token


def approve(scheduled):
    path, run, _, _, token = scheduled

    return grants.authorize(
        1, run["id"], run["revision"],
        path, token=token,
    )


def due(scheduled, monkeypatch):
    _, _, _, now, _ = scheduled

    monkeypatch.setattr(
        grants.time, "time", lambda: now + 601,
    )


@pytest.mark.parametrize("value", [
    False, 0, 1, "true", None,
])
def test_explicit_boolean_required(value):
    with pytest.raises(ValueError):
        ScheduleAuthorization(
            expected_revision=1,
            approve=value,
        )


def test_authorization(scheduled):
    result = approve(scheduled)

    assert result["status"] == "authorized"
    assert result["external_actions_allowed"] is False


def test_no_session_credentials_stored(scheduled):
    path, _, _, _, token = scheduled
    approve(scheduled)

    with connect(path) as db:
        row = dict(db.execute(
            "SELECT * FROM scheduled_execution_grants"
        ).fetchone())

    assert token not in repr(row)
    assert hash_token(token) not in repr(row)


def test_invalid_session_denied(scheduled):
    path, run, _, _, _ = scheduled

    with pytest.raises(CapabilityDenied):
        grants.authorize(
            1, run["id"], run["revision"],
            path, token="invalid",
        )


def test_revoked_session_denied(scheduled):
    path, _, _, _, token = scheduled

    SessionManager(path).revoke_session(token)

    with pytest.raises(CapabilityDenied):
        approve(scheduled)

    with connect(path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM scheduled_execution_grants"
        ).fetchone()[0] == 0


@pytest.mark.parametrize("field,offset", [
    ("expires_at", -1),
    ("last_seen_at", -1801),
    ("last_seen_at", 60),
])
def test_invalid_session_time(scheduled, field, offset):
    path, _, _, now, token = scheduled

    with connect(path) as db:
        if field == "expires_at":
            db.execute("""
                UPDATE auth_sessions
                SET created_at = ?, expires_at = ?
                WHERE token_hash = ?
            """, (now - 100, now + offset, hash_token(token)))
        else:
            db.execute("""
                UPDATE auth_sessions
                SET last_seen_at = ?
                WHERE token_hash = ?
            """, (now + offset, hash_token(token)))

    with pytest.raises(CapabilityDenied):
        approve(scheduled)


def test_duplicate_grant_denied(scheduled):
    approve(scheduled)

    with pytest.raises(workflows.WorkflowConflict):
        approve(scheduled)


def test_future_grant_not_executable(scheduled):
    path, run, _, _, _ = scheduled
    approve(scheduled)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)

    with pytest.raises(CapabilityDenied):
        workflows.claim_workflow(
            1, run["id"], path,
        )

    with pytest.raises(CapabilityDenied):
        workflows.claim_workflow(
            1, run["id"], path,
            scheduled=True,
        )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "queued"
    assert detail["steps"][0]["attempt_count"] == 0


def test_due_without_grant_denied(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled
    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_grant_survives_logout(scheduled, monkeypatch):
    path, run, _, _, token = scheduled
    approve(scheduled)

    SessionManager(path).revoke_session(token)

    due(scheduled, monkeypatch)

    assert grants.validate(
        1, run["id"], path,
    )["capability"] == "memory.context"


def test_grant_survives_database_reopen(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled
    approve(scheduled)

    initialize_database(path)
    due(scheduled, monkeypatch)

    assert grants.validate(
        1, run["id"], path,
    )["run_id"] == run["id"]


def test_grant_expiration(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled
    result = approve(scheduled)

    monkeypatch.setattr(
        grants.time, "time",
        lambda: result["expires_at"],
    )

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_revoked_grant_denied(scheduled, monkeypatch):
    path, run, _, _, token = scheduled
    approve(scheduled)

    grants.revoke(
        1, run["id"], path, token=token,
    )

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_revocation_requires_session(scheduled):
    path, run, _, _, token = scheduled
    approve(scheduled)

    SessionManager(path).revoke_session(token)

    with pytest.raises(CapabilityDenied):
        grants.revoke(
            1, run["id"], path, token=token,
        )


def test_revoke_available_during_stop(scheduled, monkeypatch):
    path, run, _, _, token = scheduled
    approve(scheduled)

    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    assert grants.revoke(
        1, run["id"], path, token=token,
    )["status"] == "revoked"


@pytest.mark.parametrize("update", [
    {"theme": "light"},
    {"emergency_stop": True},
])
def test_settings_invalidate_grant(
    scheduled, monkeypatch, update,
):
    path, run, _, _, _ = scheduled
    approve(scheduled)

    settings = load_settings(path)

    save_settings(
        settings.settings.model_copy(update=update),
        settings.revision,
        path,
    )

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_inactive_owner_denied(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled
    approve(scheduled)

    with connect(path) as db:
        db.execute("UPDATE users SET is_active=0 WHERE id=1")

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_guest_denied(scheduled, monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(CapabilityDenied):
        approve(scheduled)


def test_memory_revision_change_denied(scheduled, monkeypatch):
    path, run, memory, _, _ = scheduled
    approve(scheduled)

    workspaces.update_record(
        1, "memory", memory["id"],
        WorkspaceRecord(
            title="Changed synthetic memory",
            status="active",
        ),
        memory["revision"],
        path,
    )

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_cancelled_workflow_denied(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled
    approve(scheduled)

    workflows.cancel_workflow(
        1, run["id"], run["revision"], path,
    )

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        grants.validate(1, run["id"], path)


def test_transaction_validation(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled
    approve(scheduled)
    due(scheduled, monkeypatch)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        assert grants.validate_in_transaction(
            db, 1, run["id"],
        )["run_id"] == run["id"]

        db.execute("""
            UPDATE scheduled_execution_grants
            SET revoked_at = ?
            WHERE run_id = ?
        """, (int(time.time()), run["id"]))

        with pytest.raises(CapabilityDenied):
            grants.validate_in_transaction(
                db, 1, run["id"],
            )



def test_atomic_claim_requires_grant(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        workflows.claim_workflow(
            1, run["id"], path,
            scheduled=True,
        )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "queued"
    assert detail["steps"][0]["attempt_count"] == 0


def test_atomic_claim_accepts_valid_grant(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    assert claim is not None
    assert claim["status"] == "running"
    assert claim["attempt_count"] == 1


def test_revoked_grant_cannot_claim(scheduled, monkeypatch):
    path, run, _, _, token = scheduled

    approve(scheduled)

    grants.revoke(
        1, run["id"], path, token=token,
    )

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        workflows.claim_workflow(
            1, run["id"], path,
            scheduled=True,
        )


def test_atomic_finish_discards_revoked_output(
    scheduled, monkeypatch,
):
    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    assert claim is not None

    with connect(path) as db:
        db.execute("""
            UPDATE scheduled_execution_grants
            SET revoked_at = ?
            WHERE run_id = ?
        """, (int(time.time()), run["id"]))

    workflows.finish_workflow(
        1,
        run["id"],
        claim["id"],
        claim["lease_token"],
        path,
        output={"synthetic": "must not persist"},
        scheduled=True,
    )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "failed"
    assert detail["steps"][0]["output"] is None
    assert detail["steps"][0]["error_code"] == "permission_denied"


def test_atomic_finish_discards_changed_settings(
    scheduled, monkeypatch,
):
    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    settings = load_settings(path)

    save_settings(
        settings.settings.model_copy(
            update={"emergency_stop": True}
        ),
        settings.revision,
        path,
    )

    workflows.finish_workflow(
        1,
        run["id"],
        claim["id"],
        claim["lease_token"],
        path,
        output={"synthetic": "discard"},
        scheduled=True,
    )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "failed"
    assert detail["steps"][0]["output"] is None


def test_atomic_finish_valid_grant(scheduled, monkeypatch):
    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    workflows.finish_workflow(
        1,
        run["id"],
        claim["id"],
        claim["lease_token"],
        path,
        output={"synthetic": "completed"},
        scheduled=True,
    )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "completed"
    assert detail["steps"][0]["output"] == {
        "synthetic": "completed",
    }


def test_atomic_finish_cancellation_discards_output(
    scheduled, monkeypatch,
):
    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    current = workflows.get_workflow(
        1, run["id"], path,
    )

    workflows.cancel_workflow(
        1, run["id"], current["revision"], path,
    )

    workflows.finish_workflow(
        1,
        run["id"],
        claim["id"],
        claim["lease_token"],
        path,
        output={"synthetic": "discard"},
        scheduled=True,
    )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "cancelled"
    assert detail["steps"][0]["output"] is None


def test_restricted_entrypoint_requires_grant(
    scheduled, monkeypatch,
):
    from aegis.services.agents.scheduled_execution import (
        execute_scheduled,
    )

    path, run, _, _, _ = scheduled

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        execute_scheduled(1, run["id"], path)


def test_scheduled_entrypoint_rejects_guest(
    scheduled, monkeypatch,
):
    from aegis.services.agents.scheduled_execution import (
        execute_scheduled,
    )

    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(CapabilityDenied):
        execute_scheduled(1, run["id"], path)



def enable_background(monkeypatch):
    monkeypatch.setenv("AEGIS_BACKGROUND_SCHEDULER", "1")
    monkeypatch.setenv("AEGIS_ASSISTANT_SERVICE", "0")
    monkeypatch.setenv("AEGIS_SCHEDULER_SERVICE", "0")
    monkeypatch.setenv("AEGIS_CONTEXT_SERVICE", "0")


def test_background_disabled_by_default(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    monkeypatch.delenv(
        "AEGIS_BACKGROUND_SCHEDULER",
        raising=False,
    )

    assert bg.tick(path) == {"status": "disabled"}

    assert workflows.get_workflow(
        1, run["id"], path,
    )["status"] == "queued"


def test_background_executes_after_logout(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, token = scheduled

    enable_background(monkeypatch)
    approve(scheduled)

    SessionManager(path).revoke_session(token)

    due(scheduled, monkeypatch)

    result = bg.tick(path)

    assert result == {
        "status": "processed",
        "workflow_status": "completed",
    }

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "completed"

    output = detail["steps"][0]["output"]

    assert output["revision"] == 1
    assert output["input_bytes"] > 0
    assert output["serialized_bytes"] > 0

    assert set(output) == {
        "revision",
        "input_bytes",
        "serialized_bytes",
    }

    assert bg.tick(path) == {"status": "idle"}


def test_background_never_runs_unapproved_workflow(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, _ = scheduled

    enable_background(monkeypatch)
    due(scheduled, monkeypatch)

    assert bg.tick(path) == {"status": "idle"}

    assert workflows.get_workflow(
        1, run["id"], path,
    )["status"] == "queued"


def test_background_never_runs_future_workflow(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, _ = scheduled

    enable_background(monkeypatch)
    approve(scheduled)

    assert bg.tick(path) == {"status": "idle"}

    assert workflows.get_workflow(
        1, run["id"], path,
    )["status"] == "queued"


def test_background_closes_revoked_grant(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, token = scheduled

    enable_background(monkeypatch)
    approve(scheduled)

    grants.revoke(
        1, run["id"], path, token=token,
    )

    due(scheduled, monkeypatch)

    assert bg.tick(path) == {"status": "idle"}

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "failed"
    assert detail["steps"][0]["attempt_count"] == 0
    assert detail["steps"][0]["output"] is None


def test_background_recovers_expired_lease(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, _ = scheduled

    enable_background(monkeypatch)
    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    assert claim is not None

    with connect(path) as db:
        db.execute("""
            UPDATE workflow_steps
            SET lease_expires_at = 0
            WHERE id = ?
        """, (claim["id"],))

    result = bg.tick(path)

    assert result["workflow_status"] == "completed"

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["steps"][0]["attempt_count"] == 2


def test_background_does_not_steal_active_lease(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, _ = scheduled

    enable_background(monkeypatch)
    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    assert claim is not None

    assert bg.tick(path) == {"status": "idle"}

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "running"
    assert detail["steps"][0]["attempt_count"] == 1


def test_background_emergency_stop(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, run, _, _, _ = scheduled

    enable_background(monkeypatch)
    approve(scheduled)

    settings = load_settings(path)

    save_settings(
        settings.settings.model_copy(
            update={"emergency_stop": True}
        ),
        settings.revision,
        path,
    )

    due(scheduled, monkeypatch)

    assert bg.tick(path) == {"status": "idle"}

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "failed"
    assert detail["steps"][0]["output"] is None


def test_background_denied_in_guest_runtime(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, _, _, _, _ = scheduled

    enable_background(monkeypatch)

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "public",
    )

    assert bg.tick(path) == {"status": "disabled"}


def test_background_contention(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg

    path, _, _, _, _ = scheduled

    enable_background(monkeypatch)

    assert bg.SLOT.acquire(blocking=False)

    try:
        assert bg.tick(path) == {"status": "busy"}
    finally:
        bg.SLOT.release()


def test_background_revocation_during_handler(
    scheduled, monkeypatch,
):
    from aegis.services.agents import background_scheduler as bg
    from aegis.services.agents import scheduled_execution

    path, run, _, _, token = scheduled

    enable_background(monkeypatch)
    approve(scheduled)
    due(scheduled, monkeypatch)

    def revoke_during_operation(user_id, parameters, database):
        grants.revoke(
            1, run["id"], database, token=token,
        )

        return {
            "revision": parameters.expected_revision,
            "input_bytes": 100,
            "serialized_bytes": 150,
        }

    monkeypatch.setattr(
        scheduled_execution,
        "metrics",
        revoke_during_operation,
    )

    result = bg.tick(path)

    assert result["workflow_status"] == "failed"

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["steps"][0]["output"] is None
    assert detail["steps"][0]["error_code"] == "permission_denied"



@pytest.mark.parametrize("revoked", [False, True])
def test_manual_claim_cannot_bypass_grant(
    scheduled, monkeypatch, revoked,
):
    path, run, _, _, token = scheduled

    approve(scheduled)

    if revoked:
        grants.revoke(
            1, run["id"], path, token=token,
        )

    due(scheduled, monkeypatch)

    with pytest.raises(CapabilityDenied):
        workflows.claim_workflow(
            1, run["id"], path,
        )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "queued"
    assert detail["steps"][0]["attempt_count"] == 0


def test_manual_finish_cannot_bypass_grant(
    scheduled, monkeypatch,
):
    path, run, _, _, _ = scheduled

    approve(scheduled)
    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
        scheduled=True,
    )

    assert claim is not None

    with pytest.raises(CapabilityDenied):
        workflows.finish_workflow(
            1, run["id"],
            claim["id"],
            claim["lease_token"],
            path,
            output={"synthetic": "unauthorized"},
        )

    detail = workflows.get_workflow(
        1, run["id"], path,
    )

    assert detail["status"] == "running"
    assert detail["steps"][0]["output"] is None

    workflows.finish_workflow(
        1, run["id"],
        claim["id"],
        claim["lease_token"],
        path,
        output={"synthetic": "authorized"},
        scheduled=True,
    )

    assert workflows.get_workflow(
        1, run["id"], path,
    )["status"] == "completed"


def test_manual_workflow_without_grant_preserved(
    scheduled, monkeypatch,
):
    path, run, _, _, _ = scheduled

    due(scheduled, monkeypatch)

    claim = workflows.claim_workflow(
        1, run["id"], path,
    )

    assert claim is not None
