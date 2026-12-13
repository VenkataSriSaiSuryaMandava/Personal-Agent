"""Read-only submission readiness for private Career applications."""

import hashlib
import hmac
import os

from urllib.parse import urlsplit

from aegis.schemas.workspaces import WorkspaceRecord
from aegis.security.integration_guard import (
    IntegrationDenied,
    require_private_runtime,
)
from aegis.storage.settings import _read_settings


def submission_readiness(
    connection, user_id, application, documents,
):
    require_private_runtime()

    if type(user_id) is not int or user_id != 1:
        raise IntegrationDenied("Owner access required")

    record = WorkspaceRecord.model_validate_json(
        application["payload"]
    )

    blockers = []

    if record.status != "saved":
        blockers.append("application_not_saved")

    destination = record.reference or ""

    try:
        url = urlsplit(destination)

        valid_destination = (
            url.scheme == "https"
            and bool(url.hostname)
            and url.username is None
            and url.password is None
            and url.port in (None, 443)
            and not url.fragment
            and not any(c.isspace() for c in destination)
        )
    except ValueError:
        valid_destination = False

    if not valid_destination:
        blockers.append("job_url_unavailable")

    candidates = [
        item for item in documents
        if item["kind"] == "tailored_resume"
    ]

    latest = max(
        candidates,
        key=lambda item: item["version"],
        default=None,
    )

    resume = None

    if latest is None:
        blockers.append("tailored_resume_missing")
    else:
        saved = connection.execute("""
            SELECT content, sha256
            FROM application_documents
            WHERE id = ?
              AND user_id = ?
              AND application_id = ?
              AND kind = 'tailored_resume'
        """, (
            latest["id"],
            user_id,
            application["id"],
        )).fetchone()

        if saved is None or not hmac.compare_digest(
            hashlib.sha256(
                saved["content"].encode("utf-8")
            ).hexdigest(),
            saved["sha256"],
        ):
            blockers.append("resume_integrity_failure")
        else:
            resume = {
                "id": latest["id"],
                "title": latest["title"],
                "version": latest["version"],
            }

        if (
            latest["application_revision"]
            != application["revision"]
        ):
            blockers.append("application_changed")

    if os.getenv("AEGIS_INTEGRATIONS_ENABLED") != "1":
        blockers.append("integrations_disabled")

    if (
        os.getenv("AEGIS_EMERGENCY_STOP", "0") != "0"
        or _read_settings(connection).settings.emergency_stop
    ):
        blockers.append("emergency_stop")

    prior = connection.execute("""
        SELECT state
        FROM submission_approvals
        WHERE user_id = ?
          AND application_id = ?
          AND state IN (
              'claimed', 'confirmed', 'uncertain'
          )
        LIMIT 1
    """, (
        user_id,
        application["id"],
    )).fetchone()

    if prior:
        blockers.append("previous_submission_attempt")

    # No employer submission adapter has been approved.
    # This remains a hard execution boundary.
    blockers.append("submission_adapter_unavailable")

    return {
        "ready": False,
        "resume": resume,
        "blockers": blockers,
        "previous_state": prior["state"] if prior else None,
    }
