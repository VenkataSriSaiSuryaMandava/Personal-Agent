"""Bounded unattended execution of authorized local workflows.

The Owner backend retains all persistence and execution authority.
The Scheduler worker receives only workflow metadata.
"""

import asyncio
import logging
import os
import time

from threading import BoundedSemaphore

from starlette.concurrency import run_in_threadpool

from aegis.distributed.scheduler_host import due_workflows
from aegis.security.request_storage import public_runtime

from aegis.services.agents.execution import WorkflowBusy
from aegis.services.agents.permissions import CapabilityDenied
from aegis.services.agents.scheduled_execution import execute_scheduled
from aegis.services.agents.scheduled_grants import (
    owner_settings,
    validate_in_transaction,
)

from aegis.storage.database import connect
from aegis.storage.settings import _read_settings
from aegis.storage.workflows import (
    append_event,
    recover_expired,
    WorkflowLeaseLost,
    WorkflowConflict,
)


POLL_SECONDS = 15
MAX_RECOVERY = 20
SLOT = BoundedSemaphore(1)

LOGGER = logging.getLogger(__name__)


def enabled():
    return (
        os.getenv("AEGIS_BACKGROUND_SCHEDULER", "0") == "1"
        and os.getenv("AEGIS_RUNTIME_MODE") == "private"
        and os.getenv("AEGIS_PUBLIC_DEMO", "0") == "0"
        and os.getenv("AEGIS_DEMO_MODE", "0") == "0"
        and not public_runtime()
    )


def close_denied(db, row, now):
    status = (
        "cancelled"
        if row["cancellation_requested"]
        else "failed"
    )

    error = (
        None
        if status == "cancelled"
        else "permission_denied"
    )

    db.execute("""
        UPDATE workflow_steps
        SET status = ?,
            error_code = ?,
            output_payload = NULL,
            lease_token = NULL,
            lease_expires_at = NULL,
            updated_at = ?,
            revision = revision + 1
        WHERE user_id = 1
          AND run_id = ?
          AND id = ?
          AND status IN ('queued', 'running')
    """, (
        status, error, now,
        row["id"], row["step_id"],
    ))

    db.execute("""
        UPDATE workflow_runs
        SET status = ?,
            updated_at = ?,
            revision = revision + 1
        WHERE user_id = 1 AND id = ?
          AND status IN ('queued', 'running')
    """, (
        status, now, row["id"],
    ))

    append_event(
        db, 1, row["id"],
        "workflow." + status,
        row["step_id"],
    )


def collect(path):
    """Recover interrupted grants and select authorized due references."""

    now = int(time.time())

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        # Do not perform background maintenance in public mode.
        if not enabled():
            return []

        settings = _read_settings(db)

        rows = db.execute("""
            SELECT r.id,
                   r.workflow_type,
                   r.status,
                   r.revision,
                   r.cancellation_requested,
                   s.id AS step_id,
                   s.status AS step_status,
                   s.available_at,
                   s.attempt_count,
                   s.lease_expires_at
            FROM scheduled_execution_grants g
            JOIN workflow_runs r
              ON r.user_id = g.user_id
             AND r.id = g.run_id
            JOIN workflow_steps s
              ON s.user_id = r.user_id
             AND s.run_id = r.id
            WHERE r.user_id = 1
              AND r.workflow_type = 'memory_context'
              AND r.definition_version = 1
              AND s.step_key = 'initial'
              AND s.capability = 'memory.context'
              AND s.capability_version = 1
              AND r.status IN ('queued', 'running')
              AND r.status = s.status
              AND (
                  SELECT COUNT(*)
                  FROM workflow_steps other
                  WHERE other.user_id = r.user_id
                    AND other.run_id = r.id
              ) = 1
              AND (
                  (
                      r.status = 'queued'
                      AND (
                          s.available_at <= ?
                          OR g.revoked_at IS NOT NULL
                          OR g.settings_revision != ?
                      )
                  )
                  OR (
                      r.status = 'running'
                      AND s.lease_expires_at <= ?
                  )
              )
            ORDER BY g.scheduled_at, r.id
            LIMIT ?
        """, (
            now, settings.revision,
            now, MAX_RECOVERY,
        )).fetchall()

        selected = []

        for original in rows:
            row = dict(original)

            try:
                validate_in_transaction(
                    db, 1, row["id"],
                )

            except CapabilityDenied:
                close_denied(db, row, now)
                continue

            if row["status"] == "running":
                recover_expired(
                    db, 1, row["id"], now,
                )

                current = db.execute("""
                    SELECT r.status,
                           r.revision,
                           r.cancellation_requested,
                           s.available_at,
                           s.attempt_count
                    FROM workflow_runs r
                    JOIN workflow_steps s
                      ON s.user_id = r.user_id
                     AND s.run_id = r.id
                    WHERE r.user_id = 1
                      AND r.id = ?
                      AND s.id = ?
                """, (
                    row["id"], row["step_id"],
                )).fetchone()

                if current is None:
                    continue

                row.update(dict(current))

            if (
                row["status"] != "queued"
                or row["attempt_count"] >= 3
            ):
                continue

            selected.append({
                "id": row["id"],
                "workflow_type": row["workflow_type"],
                "status": row["status"],
                "available_at": row["available_at"],
                "revision": row["revision"],
                "attempt_count": row["attempt_count"],
                "cancellation_requested": bool(
                    row["cancellation_requested"]
                ),
            })

        return selected


def tick(path):
    if not enabled():
        return {"status": "disabled"}

    if not SLOT.acquire(blocking=False):
        return {"status": "busy"}

    try:
        candidates = collect(path)

        if not candidates:
            return {"status": "idle"}

        with connect(path) as db:
            owner_settings(db, 1)

        selected = due_workflows(
            candidates,
            int(time.time()),
            limit=1,
        )["selected"]

        if not selected:
            return {"status": "idle"}

        identifier = selected[0]["id"]

        # The execution engine revalidates and atomically claims.
        try:
            result = execute_scheduled(
                1, identifier, path,
            )

        except WorkflowBusy:
            return {"status": "busy"}

        except (
            CapabilityDenied,
            WorkflowLeaseLost,
            WorkflowConflict,
        ):
            return {"status": "deferred"}

        return {
            "status": "processed",
            "workflow_status": result["status"],
        }

    finally:
        SLOT.release()


async def run_loop(path, stop):
    while not stop.is_set():
        try:
            await run_in_threadpool(tick, path)

        except Exception:
            # Never emit identifiers, records, credentials
            # or private exception payloads into logs.
            LOGGER.warning(
                "Background scheduler cycle unavailable"
            )

        try:
            await asyncio.wait_for(
                stop.wait(),
                timeout=POLL_SECONDS,
            )
        except TimeoutError:
            pass
