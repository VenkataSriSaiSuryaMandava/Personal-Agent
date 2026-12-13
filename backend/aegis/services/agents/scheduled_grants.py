"""Durable authorization for scheduled local memory workflows."""

import hashlib
import json
import os
import time

from aegis.security.request_storage import public_runtime
from aegis.security.scheduled_session import require_session
from aegis.services.agents.permissions import CapabilityDenied
from aegis.services.agents.registry import resolve_capability
from aegis.storage.database import connect
from aegis.storage.settings import _read_settings
from aegis.storage.workflows import (
    append_event,
    canonical_id,
    WorkflowConflict,
)


CAPABILITY = "memory.context"
GRANT_WINDOW = 86400


def runtime_check(user_id, *, allow_stop=False):
    if (
        type(user_id) is not int
        or user_id != 1
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or public_runtime()
        or (
            not allow_stop
            and os.getenv("AEGIS_EMERGENCY_STOP", "0") != "0"
        )
    ):
        raise CapabilityDenied("Scheduled execution unavailable")


def owner_settings(db, user_id):
    runtime_check(user_id)

    owner = db.execute(
        "SELECT is_active FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()

    settings = _read_settings(db)

    if (
        owner is None
        or owner["is_active"] != 1
        or settings.settings.emergency_stop
    ):
        raise CapabilityDenied("Scheduled execution unavailable")

    return settings


def workflow(db, user_id, run_id):
    rows = db.execute("""
        SELECT r.id, r.workflow_type,
               r.definition_version, r.revision,
               r.status, r.cancellation_requested,
               r.target_id,
               s.id AS step_id,
               s.step_key,
               s.capability,
               s.capability_version,
               s.input_payload,
               s.available_at,
               s.attempt_count,
               s.status AS step_status
        FROM workflow_runs r
        JOIN workflow_steps s
          ON s.user_id = r.user_id
         AND s.run_id = r.id
        WHERE r.user_id = ?
          AND r.id = ?
    """, (user_id, run_id)).fetchall()

    if len(rows) != 1:
        raise CapabilityDenied("Scheduled workflow unavailable")

    row = dict(rows[0])

    if (
        row["workflow_type"] != "memory_context"
        or row["definition_version"] != 1
        or row["step_key"] != "initial"
        or row["capability"] != CAPABILITY
        or row["capability_version"] != 1
        or row["cancellation_requested"]
    ):
        raise CapabilityDenied("Scheduled capability unavailable")

    capability = resolve_capability(CAPABILITY)

    if not capability.retry_safe or capability.version != 1:
        raise CapabilityDenied("Scheduled capability changed")

    parameters = capability.input_model.model_validate_json(
        row["input_payload"]
    )

    if str(parameters.memory_id) != row["target_id"]:
        raise CapabilityDenied("Scheduled target changed")

    target = db.execute("""
        SELECT revision
        FROM workspace_records
        WHERE user_id = ?
          AND workspace = 'memory'
          AND id = ?
          AND json_extract(payload, '$.status') = 'active'
    """, (user_id, row["target_id"])).fetchone()

    if (
        target is None
        or target["revision"] != parameters.expected_revision
    ):
        raise CapabilityDenied("Scheduled memory changed")

    return row


def digest(row):
    fields = (
        "id", "workflow_type", "definition_version",
        "target_id", "step_id", "step_key",
        "capability", "capability_version",
        "input_payload",
    )

    encoded = json.dumps(
        {name: row[name] for name in fields},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def authorize(user_id, run_id, expected_revision, path, *, token):
    runtime_check(user_id)

    if (
        type(expected_revision) is not int
        or not 1 <= expected_revision <= 9007199254740991
    ):
        raise ValueError("Invalid revision")

    run_id = canonical_id(run_id)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())

        require_session(db, user_id, token, now)

        settings = owner_settings(db, user_id)
        row = workflow(db, user_id, run_id)

        if row["revision"] != expected_revision:
            raise WorkflowConflict()

        if (
            row["status"] != "queued"
            or row["step_status"] != "queued"
            or row["attempt_count"] != 0
            or not now < row["available_at"] <= now + 30 * 86400
        ):
            raise CapabilityDenied("Future scheduled workflow required")

        existing = db.execute("""
            SELECT 1
            FROM scheduled_execution_grants
            WHERE user_id = ? AND run_id = ?
        """, (user_id, run_id)).fetchone()

        if existing is not None:
            raise WorkflowConflict()

        expires_at = row["available_at"] + GRANT_WINDOW

        db.execute("""
            INSERT INTO scheduled_execution_grants (
                user_id, run_id, capability,
                capability_version, input_digest,
                settings_revision, scheduled_at,
                created_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id, run_id, CAPABILITY, 1,
            digest(row), settings.revision,
            row["available_at"], now, expires_at,
        ))

        append_event(
            db, user_id, run_id,
            "workflow.schedule_authorized",
            row["step_id"],
        )

        return {
            "run_id": run_id,
            "capability": CAPABILITY,
            "scheduled_at": row["available_at"],
            "expires_at": expires_at,
            "status": "authorized",
            "external_actions_allowed": False,
        }


def validate_in_transaction(db, user_id, run_id):
    settings = owner_settings(db, user_id)
    row = workflow(db, user_id, run_id)

    grant = db.execute("""
        SELECT *
        FROM scheduled_execution_grants
        WHERE user_id = ? AND run_id = ?
    """, (user_id, run_id)).fetchone()

    now = int(time.time())

    if (
        grant is None
        or grant["revoked_at"] is not None
        or grant["capability"] != CAPABILITY
        or grant["capability_version"] != 1
        or grant["settings_revision"] != settings.revision
        or grant["input_digest"] != digest(row)
        or not grant["scheduled_at"] <= now < grant["expires_at"]
        or row["available_at"] > now
        or row["status"] not in {"queued", "running"}
        or row["step_status"] != row["status"]
        or row["attempt_count"] > 3
        or (
            row["status"] == "queued"
            and row["attempt_count"] >= 3
        )
    ):
        raise CapabilityDenied("Scheduled execution not authorized")

    return {
        "run_id": run_id,
        "capability": CAPABILITY,
        "expires_at": grant["expires_at"],
    }


def validate(user_id, run_id, path):
    runtime_check(user_id)

    with connect(path) as db:
        db.execute("BEGIN")

        return validate_in_transaction(
            db, user_id, canonical_id(run_id),
        )


def revoke(user_id, run_id, path, *, token):
    runtime_check(user_id, allow_stop=True)
    run_id = canonical_id(run_id)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())

        require_session(db, user_id, token, now)

        row = db.execute("""
            SELECT revoked_at
            FROM scheduled_execution_grants
            WHERE user_id = ? AND run_id = ?
        """, (user_id, run_id)).fetchone()

        if row is None:
            raise LookupError("Authorization unavailable")

        if row["revoked_at"] is None:
            db.execute("""
                UPDATE scheduled_execution_grants
                SET revoked_at = ?
                WHERE user_id = ? AND run_id = ?
            """, (now, user_id, run_id))

            append_event(
                db, user_id, run_id,
                "workflow.schedule_revoked",
            )

        return {
            "run_id": run_id,
            "status": "revoked",
        }
