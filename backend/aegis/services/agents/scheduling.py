"""Owner-scoped scheduling projection.

Selection is not a claim or execution grant.
"""

import os
import time

from aegis.distributed.scheduler_host import due_workflows
from aegis.security.request_storage import public_runtime
from aegis.services.agents.permissions import CapabilityDenied
from aegis.storage.database import connect
from aegis.storage.settings import load_settings


def authorize_scheduler(user_id, path):
    if (
        type(user_id) is not int
        or user_id != 1
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_EMERGENCY_STOP", "0") != "0"
        or public_runtime()
        or load_settings(path).settings.emergency_stop
    ):
        raise CapabilityDenied("Scheduling unavailable")


def candidates(user_id, now, path):
    with connect(path) as connection:
        rows = connection.execute(
            """
            SELECT r.id,
                   r.workflow_type,
                   r.status,
                   r.revision,
                   r.cancellation_requested,
                   s.available_at,
                   s.attempt_count
            FROM workflow_runs r
            JOIN workflow_steps s
              ON s.user_id = r.user_id
             AND s.run_id = r.id
            WHERE r.user_id = ?
              AND r.status = 'queued'
              AND r.cancellation_requested = 0
              AND r.definition_version = 1
              AND s.step_key = 'initial'
              AND s.status = 'queued'
              AND s.available_at <= ?
              AND s.attempt_count < 3
              AND (
                  SELECT COUNT(*)
                  FROM workflow_steps other
                  WHERE other.user_id = r.user_id
                    AND other.run_id = r.id
              ) = 1
            ORDER BY s.available_at, r.id
            LIMIT 100
            """,
            (user_id, now),
        ).fetchall()

    result = []

    for row in rows:
        item = dict(row)

        item["cancellation_requested"] = bool(
            item["cancellation_requested"]
        )

        result.append(item)

    return result


def inspect_due(user_id, path, limit=10):
    authorize_scheduler(user_id, path)

    now = int(time.time())

    selected = due_workflows(
        candidates(user_id, now, path),
        now,
        limit,
    )

    authorize_scheduler(user_id, path)

    # Re-read eligibility after the worker returns.
    current = {
        (
            item["id"],
            item["revision"],
            item["available_at"],
        )
        for item in candidates(
            user_id, now, path,
        )
    }

    if any(
        (
            item["id"],
            item["revision"],
            item["available_at"],
        ) not in current
        for item in selected["selected"]
    ):
        raise LookupError("Scheduling state changed")

    return selected
