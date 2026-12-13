"""Local, immutable application-specific document versions."""

import hashlib
import time
import unicodedata

from uuid import UUID, uuid4

from aegis.schemas.workspaces import WorkspaceRecord
from aegis.storage.database import DATABASE_PATH, connect
from aegis.storage.career import CareerNotFound, CareerConflict


KINDS = frozenset({
    "tailored_resume",
    "cover_letter",
    "application_package",
})

MAX_VERSIONS = 20
MAX_DOCUMENT_BYTES = 400000
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_DOCUMENTS = 1000


def canonical_id(value):
    return str(UUID(str(value)))


def validate_text(value, maximum):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > maximum
    ):
        raise ValueError("Invalid document text")

    value.encode("utf-8", errors="strict")

    if any(
        unicodedata.category(char) == "Cc"
        and char not in "\n\r\t"
        for char in value
    ):
        raise ValueError("Invalid document characters")

    return value


def application_row(connection, user_id, application_id):
    row = connection.execute("""
        SELECT id, revision, payload
        FROM workspace_records
        WHERE user_id = ?
            AND id = ?
            AND workspace = 'jobs'
    """, (user_id, application_id)).fetchone()

    if row is None:
        raise CareerNotFound()

    return row


def create_document(
    user_id,
    application_id,
    *,
    kind,
    title,
    content,
    source_resume_id,
    expected_resume_revision,
    expected_profile_revision,
    expected_application_revision,
    generation_version,
    path=DATABASE_PATH,
    before_write=None,
):
    """Persist reviewed local content without changing its sources."""
    application_id = canonical_id(application_id)
    source_resume_id = canonical_id(source_resume_id)

    if kind not in KINDS:
        raise ValueError("Invalid document kind")

    title = validate_text(title, 160).strip()
    content = validate_text(content, 100000)

    generation_version = validate_text(
        generation_version, 80,
    ).strip()

    if any(char in title + generation_version
           for char in "\n\r\t"):
        raise ValueError("Invalid document metadata")

    for value, minimum in (
        (expected_resume_revision, 1),
        (expected_profile_revision, 0),
        (expected_application_revision, 1),
    ):
        if (
            type(value) is not int
            or not minimum <= value <= 9007199254740991
        ):
            raise ValueError("Invalid document source revision")

    encoded = content.encode("utf-8")

    if len(encoded) > MAX_DOCUMENT_BYTES:
        raise ValueError("Document size limit reached")

    digest = hashlib.sha256(encoded).hexdigest()
    identifier = str(uuid4())

    # Session validation may write to auth_sessions.
    # Complete it before acquiring the document write lock.
    if before_write is not None:
        before_write()

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        application = application_row(
            connection, user_id, application_id,
        )

        resume = connection.execute("""
            SELECT id, revision, sha256, is_active
            FROM resume_versions
            WHERE user_id = ? AND id = ?
        """, (
            user_id, source_resume_id,
        )).fetchone()

        if resume is None:
            raise CareerNotFound()

        profile = connection.execute("""
            SELECT revision
            FROM career_profiles
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        profile_revision = (
            profile["revision"] if profile else 0
        )

        if (
            application["revision"]
                != expected_application_revision
            or resume["is_active"] != 1
            or resume["revision"]
                != expected_resume_revision
            or profile_revision
                != expected_profile_revision
        ):
            raise CareerConflict(
                "Document sources changed"
            )

        count, size = connection.execute("""
            SELECT COUNT(*),
                COALESCE(SUM(size_bytes), 0)
            FROM application_documents
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        version = connection.execute("""
            SELECT COALESCE(MAX(version), 0) + 1
            FROM application_documents
            WHERE user_id = ?
                AND application_id = ?
                AND kind = ?
        """, (
            user_id, application_id, kind,
        )).fetchone()[0]

        if (
            count >= MAX_DOCUMENTS
            or version > MAX_VERSIONS
            or size + len(encoded) > MAX_TOTAL_BYTES
        ):
            raise CareerConflict(
                "Application document storage limit reached"
            )

        connection.execute("""
            INSERT INTO application_documents (
                id, user_id, application_id,
                kind, version, title,
                content, size_bytes, sha256,
                source_resume_id,
                source_resume_revision,
                source_resume_sha256,
                profile_revision,
                application_revision,
                generation_version,
                created_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, (
            identifier,
            user_id,
            application_id,
            kind,
            version,
            title,
            content,
            len(encoded),
            digest,
            source_resume_id,
            resume["revision"],
            resume["sha256"],
            profile_revision,
            application["revision"],
            generation_version,
            int(time.time()),
        ))

    return get_document(
        user_id, application_id, identifier, path,
    )


def get_document(
    user_id,
    application_id,
    identifier,
    path=DATABASE_PATH,
):
    application_id = canonical_id(application_id)
    identifier = canonical_id(identifier)

    with connect(path) as connection:
        row = connection.execute("""
            SELECT d.*
            FROM application_documents d
            JOIN workspace_records a
                ON a.id = d.application_id
                AND a.user_id = d.user_id
            WHERE d.user_id = ?
                AND d.application_id = ?
                AND d.id = ?
                AND a.workspace = 'jobs'
        """, (
            user_id, application_id, identifier,
        )).fetchone()

    if row is None:
        raise CareerNotFound()

    result = dict(row)
    result.pop("user_id")

    if hashlib.sha256(
        result["content"].encode("utf-8")
    ).hexdigest() != result["sha256"]:
        raise CareerConflict(
            "Document integrity check failed"
        )

    return result


def list_documents(
    user_id,
    application_id,
    path=DATABASE_PATH,
):
    application_id = canonical_id(application_id)

    with connect(path) as connection:
        connection.execute("BEGIN")

        application_row(
            connection, user_id, application_id,
        )

        rows = connection.execute("""
            SELECT
                id, application_id, kind,
                version, title, size_bytes, sha256,
                source_resume_id,
                source_resume_revision,
                source_resume_sha256,
                profile_revision,
                application_revision,
                generation_version,
                created_at
            FROM application_documents
            WHERE user_id = ? AND application_id = ?
            ORDER BY kind, version DESC
        """, (
            user_id, application_id,
        )).fetchall()

    return [dict(row) for row in rows]



def linked_job_description(connection, user_id, application_id, reference):
    """Resolve saved listing identities within the current workspace."""
    from aegis.services.public_job_intelligence import assessment_text
    from aegis.storage.job_intelligence import get_intelligence

    rows = connection.execute("""
        SELECT j.id, j.description, j.posting_url
        FROM job_application_links a
        JOIN job_sources s ON s.user_id = a.user_id
            AND s.provider = a.provider AND s.board = a.board
        JOIN job_listings j ON j.source_id = s.id
            AND j.user_id = a.user_id AND j.external_id = a.external_id
        WHERE a.user_id = ? AND a.application_id = ?
            AND trim(j.description) != ''
        ORDER BY (j.posting_url = ?) DESC, j.id
        LIMIT 2
    """, (user_id, application_id, reference)).fetchall()

    if not rows:
        return ""
    if len(rows) == 1 or rows[0]["posting_url"] == reference != rows[1]["posting_url"]:
        row = rows[0]
        intelligence = get_intelligence(connection, user_id, row["id"], row["description"])
        return assessment_text(row["description"], intelligence)
    return ""



def document_context(
    user_id, application_id, path=DATABASE_PATH,
):
    """Return source revisions without copying master resume content."""
    application_id = canonical_id(application_id)

    with connect(path) as connection:
        connection.execute("BEGIN")

        application = application_row(
            connection, user_id, application_id,
        )

        record = WorkspaceRecord.model_validate_json(application["payload"])
        description = linked_job_description(
            connection, user_id, application_id, record.reference,
        )

        profile = connection.execute("""
            SELECT revision FROM career_profiles
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        resume = connection.execute("""
            SELECT id, title, revision
            FROM resume_versions
            WHERE user_id = ?
                AND is_active = 1
        """, (user_id,)).fetchone()

        rows = connection.execute("""
            SELECT
                id, application_id, kind, version,
                title, size_bytes, sha256,
                source_resume_id,
                source_resume_revision,
                source_resume_sha256,
                profile_revision,
                application_revision,
                generation_version,
                created_at
            FROM application_documents
            WHERE user_id = ?
                AND application_id = ?
            ORDER BY kind, version DESC
        """, (user_id, application_id)).fetchall()

        from aegis.storage.submission_readiness import (
            submission_readiness,
        )

        submission = submission_readiness(
            connection,
            user_id,
            application,
            rows,
        )

    return {
        "submission": submission,
        "application_id": application_id,
        "job": {
            "role": record.title,
            "company": record.detail,
            "description": description,
        },
        "application_revision": application["revision"],
        "profile_revision": profile["revision"] if profile else 0,
        "master_resume": dict(resume) if resume else None,
        "documents": [dict(row) for row in rows],
    }
