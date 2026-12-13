"""Persistent, single-use submission authorization.

External adapters remain disabled until independently approved
and connected to the server-side execution boundary.
"""

import hashlib
import hmac
import os
import time

from uuid import UUID, uuid4

from aegis.storage.database import DATABASE_PATH, connect
from aegis.storage.settings import load_settings
from aegis.security.request_storage import public_runtime


class SubmissionDenied(Exception):
    pass


MAX_DAILY_APPLICATIONS = 20
MAX_APPROVAL_SECONDS = 3600


def check_owner(user_id, path, reauthorize):
    reauthorize()

    if (
        type(user_id) is not int
        or user_id != 1
        or public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        or os.getenv("AEGIS_EMERGENCY_STOP", "0") != "0"
        or load_settings(path).settings.emergency_stop
    ):
        raise SubmissionDenied("Submission unavailable")


def identifier(value):
    return str(UUID(str(value)))


def get_document(connection, user_id, application_id, document_id):
    row = connection.execute("""
        SELECT
            d.id,
            d.sha256,
            d.content,
            w.revision AS current_revision,
            w.payload AS application_payload
        FROM application_documents d
        JOIN workspace_records w
            ON w.id = d.application_id
            AND w.user_id = d.user_id
        WHERE d.id = ?
          AND d.user_id = ?
          AND d.application_id = ?
          AND d.kind = 'tailored_resume'
          AND w.workspace = 'jobs'
    """, (
        document_id,
        user_id,
        application_id,
    )).fetchone()

    if row is None:
        raise SubmissionDenied("Resume version unavailable")

    digest = hashlib.sha256(
        row["content"].encode("utf-8")
    ).hexdigest()

    if not hmac.compare_digest(digest, row["sha256"]):
        raise SubmissionDenied("Document integrity failure")

    return row


from aegis.storage.submission_schema import install_schema


def application_digest(row):
    return hashlib.sha256(
        row["application_payload"].encode("utf-8")
    ).hexdigest()


def approve_submission(
    user_id,
    application_id,
    document_id,
    *,
    adapter,
    destination,
    reauthorize,
    path=DATABASE_PATH,
):
    check_owner(user_id, path, reauthorize)

    application_id = identifier(application_id)
    document_id = identifier(document_id)

    if (
        not isinstance(adapter, str)
        or not adapter
        or len(adapter) > 80
        or not isinstance(destination, str)
        or not destination.startswith("https://")
        or len(destination) > 2000
    ):
        raise SubmissionDenied("Invalid submission target")

    # No external adapter is currently authorized.
    # Adding an adapter requires reviewed server-side
    # registration, destination validation and tests.
    raise SubmissionDenied("External submission adapter unavailable")


def claim_submission(
    user_id,
    approval_id,
    *,
    reauthorize,
    daily_limit=MAX_DAILY_APPLICATIONS,
    path=DATABASE_PATH,
):
    check_owner(user_id, path, reauthorize)

    if (
        type(daily_limit) is not int
        or not 1 <= daily_limit <= MAX_DAILY_APPLICATIONS
    ):
        raise SubmissionDenied("Invalid application limit")

    approval_id = identifier(approval_id)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        now = int(time.time())

        row = connection.execute("""
            SELECT *
            FROM submission_approvals
            WHERE id = ?
              AND user_id = ?
              AND state = 'approved'
              AND created_at <= ?
              AND expires_at > ?
        """, (
            approval_id,
            user_id,
            now,
            now,
        )).fetchone()

        if row is None:
            raise SubmissionDenied(
                "Approval unavailable or expired"
            )

        document = get_document(
            connection,
            user_id,
            row["application_id"],
            row["document_id"],
        )

        if (
            document["sha256"] != row["document_sha256"]
            or document["current_revision"]
                != row["application_revision"]
            or application_digest(document)
                != row["application_sha256"]
        ):
            raise SubmissionDenied(
                "Application changed after approval"
            )

        count = connection.execute("""
            SELECT COUNT(*)
            FROM submission_approvals
            WHERE user_id = ?
              AND claimed_at >= ?
        """, (
            user_id,
            now - 86400,
        )).fetchone()[0]

        if count >= daily_limit:
            raise SubmissionDenied(
                "Daily application limit reached"
            )

        # Fail closed until a trusted external adapter
        # is registered and independently authorized.
        raise SubmissionDenied(
            "External submission execution disabled"
        )


# Transaction-bound approval lifecycle.
# Only reviewed, server-registered adapters may participate.
# An empty registry deliberately prevents external authorization.

import json

from aegis.security.integration_guard import (
    require_private_runtime,
    require_integration_permission,
    IntegrationDenied,
)

REGISTERED_ADAPTERS = {}


def require_registered_destination(adapter, destination):
    validator = REGISTERED_ADAPTERS.get(adapter)

    if validator is None:
        raise SubmissionDenied(
            "Submission platform is not supported"
        )

    if not validator(destination):
        raise SubmissionDenied(
            "Submission destination is not authorized"
        )


def authorize_transaction(connection, user_id, token, now):
    try:
        return require_integration_permission(
            connection, user_id, token, now=now,
        )
    except IntegrationDenied:
        raise SubmissionDenied(
            "Submission authorization denied"
        ) from None


def validate_application(document, destination):
    application = json.loads(
        document["application_payload"]
    )

    if application.get("status") != "saved":
        raise SubmissionDenied(
            "Application is not eligible for submission"
        )

    if application.get("reference") != destination:
        raise SubmissionDenied(
            "Submission destination differs from saved application"
        )


def create_approval(
    user_id,
    token,
    application_id,
    document_id,
    *,
    adapter,
    destination,
    expires_in=900,
    path=DATABASE_PATH,
):
    require_private_runtime()

    application_id = identifier(application_id)
    document_id = identifier(document_id)

    if (
        type(expires_in) is not int
        or not 1 <= expires_in <= MAX_APPROVAL_SECONDS
    ):
        raise SubmissionDenied("Invalid approval lifetime")

    if (
        not isinstance(adapter, str)
        or not isinstance(destination, str)
        or len(destination) > 2000
        or not destination.startswith("https://")
    ):
        raise SubmissionDenied("Invalid destination")

    require_registered_destination(adapter, destination)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        now = int(time.time())

        authorize_transaction(
            connection, user_id, token, now,
        )

        document = get_document(
            connection,
            user_id,
            application_id,
            document_id,
        )

        validate_application(document, destination)

        previous = connection.execute("""
            SELECT id FROM submission_approvals
            WHERE user_id = ?
              AND application_id = ?
              AND state IN (
                  'claimed', 'confirmed', 'uncertain'
              )
        """, (user_id, application_id)).fetchone()

        if previous:
            raise SubmissionDenied(
                "Application already submitted or awaiting reconciliation"
            )

        # A replacement approval invalidates previous
        # unused approvals for this application.
        connection.execute("""
            UPDATE submission_approvals
            SET state = 'revoked'
            WHERE user_id = ?
              AND application_id = ?
              AND state = 'approved'
        """, (user_id, application_id))

        approval_id = str(uuid4())

        connection.execute("""
            INSERT INTO submission_approvals (
                id, user_id, application_id,
                document_id, document_sha256,
                application_revision,
                application_sha256,
                adapter, destination,
                created_at, expires_at, state
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, 'approved'
            )
        """, (
            approval_id,
            user_id,
            application_id,
            document_id,
            document["sha256"],
            document["current_revision"],
            application_digest(document),
            adapter,
            destination,
            now,
            now + expires_in,
        ))

        return approval_id


def claim_approval(
    user_id,
    token,
    approval_id,
    *,
    path=DATABASE_PATH,
):
    require_private_runtime()

    approval_id = identifier(approval_id)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        now = int(time.time())

        authorize_transaction(
            connection, user_id, token, now,
        )

        approval = connection.execute("""
            SELECT *
            FROM submission_approvals
            WHERE id = ?
              AND user_id = ?
              AND state = 'approved'
              AND created_at <= ?
              AND expires_at > ?
        """, (
            approval_id, user_id, now, now,
        )).fetchone()

        if approval is None:
            raise SubmissionDenied(
                "Approval unavailable or expired"
            )

        require_registered_destination(
            approval["adapter"],
            approval["destination"],
        )

        document = get_document(
            connection,
            user_id,
            approval["application_id"],
            approval["document_id"],
        )

        validate_application(
            document, approval["destination"],
        )

        if (
            document["sha256"]
                != approval["document_sha256"]
            or document["current_revision"]
                != approval["application_revision"]
            or application_digest(document)
                != approval["application_sha256"]
        ):
            raise SubmissionDenied(
                "Application changed after approval"
            )

        previous = connection.execute("""
            SELECT id
            FROM submission_approvals
            WHERE user_id = ?
              AND application_id = ?
              AND state IN (
                  'claimed', 'confirmed', 'uncertain'
              )
        """, (
            user_id,
            approval["application_id"],
        )).fetchone()

        if previous:
            raise SubmissionDenied(
                "Duplicate submission prevented"
            )

        count = connection.execute("""
            SELECT COUNT(*)
            FROM submission_approvals
            WHERE user_id = ?
              AND claimed_at >= ?
        """, (user_id, now - 86400)).fetchone()[0]

        if count >= MAX_DAILY_APPLICATIONS:
            raise SubmissionDenied(
                "Daily submission limit reached"
            )

        changed = connection.execute("""
            UPDATE submission_approvals
            SET state = 'claimed', claimed_at = ?
            WHERE id = ?
              AND user_id = ?
              AND state = 'approved'
        """, (
            now, approval_id, user_id,
        )).rowcount

        if changed != 1:
            raise SubmissionDenied(
                "Approval already consumed"
            )

        # This is an internal execution grant.
        # Do not expose its private contents through an API.
        return {
            "approval_id": approval_id,
            "application_id": approval["application_id"],
            "document_id": approval["document_id"],
            "document_sha256": approval["document_sha256"],
            "adapter": approval["adapter"],
            "destination": approval["destination"],
        }


def revoke_approval(
    user_id,
    token,
    approval_id,
    *,
    path=DATABASE_PATH,
):
    require_private_runtime()

    approval_id = identifier(approval_id)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        from aegis.security.integration_guard import (
            require_session,
        )

        require_session(connection, user_id, token)

        changed = connection.execute("""
            UPDATE submission_approvals
            SET state = 'revoked'
            WHERE id = ?
              AND user_id = ?
              AND state = 'approved'
        """, (approval_id, user_id)).rowcount

        return changed == 1


def mark_uncertain(
    user_id,
    token,
    approval_id,
    *,
    path=DATABASE_PATH,
):
    """Prevent automatic retries after an ambiguous outcome."""

    require_private_runtime()

    approval_id = identifier(approval_id)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        from aegis.security.integration_guard import (
            require_session,
        )

        require_session(connection, user_id, token)

        changed = connection.execute("""
            UPDATE submission_approvals
            SET state = 'uncertain'
            WHERE id = ?
              AND user_id = ?
              AND state = 'claimed'
        """, (approval_id, user_id)).rowcount

        return changed == 1
