import json
import sqlite3
import time

from pathlib import Path
from uuid import uuid4

from aegis.schemas.workspaces import (
    STATUSES,
    WorkspaceRecord,
    validate_record,
)

from aegis.storage.database import (
    DATABASE_PATH,
    connect,
)


class RecordNotFound(Exception):
    pass


class RecordConflict(Exception):
    pass


def serialize(row):
    payload = WorkspaceRecord.model_validate(
        json.loads(row["payload"])
    ).model_dump()

    return {
        **payload,
        "id": row["id"],
        "workspace": row["workspace"],
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_records(
    user_id: int,
    workspace: str,
    limit: int = 100,
    offset: int = 0,
    path: Path = DATABASE_PATH,
):
    if workspace not in STATUSES:
        raise ValueError("Invalid workspace")

    if not 1 <= limit <= 100:
        raise ValueError("Invalid limit")

    if not 0 <= offset <= 1000000:
        raise ValueError("Invalid offset")

    with connect(path) as connection:
        rows = connection.execute("""
            SELECT *
            FROM workspace_records
            WHERE user_id = ? AND workspace = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT ? OFFSET ?
        """, (
            user_id,
            workspace,
            limit,
            offset,
        )).fetchall()

    return [serialize(row) for row in rows]


def list_page(
    user_id: int,
    workspace: str,
    limit: int = 100,
    offset: int = 0,
    path: Path = DATABASE_PATH,
):
    if workspace not in STATUSES:
        raise ValueError("Invalid workspace")

    if not 1 <= limit <= 100:
        raise ValueError("Invalid limit")

    if not 0 <= offset <= 1000000:
        raise ValueError("Invalid offset")

    with connect(path) as connection:
        rows = connection.execute("""
            SELECT *
            FROM workspace_records
            WHERE user_id = ? AND workspace = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT ? OFFSET ?
        """, (
            user_id,
            workspace,
            limit + 1,
            offset,
        )).fetchall()

        records = [serialize(row) for row in rows[:limit]]
        if workspace == "jobs" and records:
            ids = [record["id"] for record in records]
            locations = connection.execute("""
                SELECT a.application_id, min(j.location) AS location
                FROM job_application_links a
                JOIN job_sources s ON s.user_id = a.user_id
                    AND s.provider = a.provider AND s.board = a.board
                JOIN job_listings j ON j.user_id = a.user_id
                    AND j.source_id = s.id AND j.external_id = a.external_id
                WHERE a.user_id = ? AND a.application_id IN (SELECT value FROM json_each(?))
                    AND j.location != ''
                GROUP BY a.application_id
                HAVING count(DISTINCT j.location) = 1
            """, (user_id, json.dumps(ids))).fetchall()
            by_id = {row["application_id"]: row["location"] for row in locations}
            for record in records:
                if record["id"] in by_id:
                    record["location"] = by_id[record["id"]]

    return {
        "records": records,
        "next_offset": (
            offset + limit
            if len(rows) > limit
            and offset + limit <= 1000000
            else None
        ),
    }


def list_audit_events(
    user_id: int,
    limit: int = 100,
    path: Path = DATABASE_PATH,
):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid audit limit")

    with connect(path) as connection:
        rows = connection.execute("""
            SELECT id, workspace, record_id,
                   event_type, revision, created_at
            FROM workspace_audit_events
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (user_id, limit)).fetchall()

    return [dict(row) for row in rows]


def counts(
    user_id: int,
    path: Path = DATABASE_PATH,
):
    result = {
        workspace: 0
        for workspace in STATUSES
    }

    with connect(path) as connection:
        rows = connection.execute("""
            SELECT workspace, COUNT(*) AS total
            FROM workspace_records
            WHERE user_id = ?
            GROUP BY workspace
        """, (user_id,)).fetchall()

    for row in rows:
        result[row["workspace"]] = row["total"]

    return result


def create_record(
    user_id: int,
    workspace: str,
    record: WorkspaceRecord,
    path: Path = DATABASE_PATH,
):
    if workspace == "tasks":
        from aegis.distributed.tasks_host import prepare_task

        record = prepare_task("create", record)
    else:
        record = validate_record(workspace, record)

    identifier = str(uuid4())
    now = int(time.time())

    with connect(path) as connection:
        connection.execute("""
            INSERT INTO workspace_records (
                id, user_id, workspace, payload,
                revision, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 1, ?, ?)
        """, (
            identifier,
            user_id,
            workspace,
            record.model_dump_json(),
            now,
            now,
        ))

    return {
        **record.model_dump(),
        "id": identifier,
        "workspace": workspace,
        "revision": 1,
        "created_at": now,
        "updated_at": now,
    }


def update_record(
    user_id: int,
    workspace: str,
    identifier: str,
    record: WorkspaceRecord,
    expected_revision: int,
    path: Path = DATABASE_PATH,
):
    if workspace == "tasks":
        from aegis.distributed.tasks_host import prepare_task

        if expected_revision >= 9007199254740991:
            raise RecordConflict()

        record = prepare_task(
            "update", record, expected_revision,
        )
    else:
        record = validate_record(workspace, record)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT *
            FROM workspace_records
            WHERE user_id = ?
                AND workspace = ?
                AND id = ?
        """, (
            user_id,
            workspace,
            identifier,
        )).fetchone()

        if row is None:
            raise RecordNotFound()

        if row["revision"] != expected_revision:
            raise RecordConflict()

        now = max(
            int(time.time()),
            row["updated_at"],
        )

        if expected_revision >= 9007199254740991:
            raise RecordConflict()

        revision = expected_revision + 1

        if workspace == "calendar":
            linked = connection.execute(
                "SELECT id,zone FROM owner_notes WHERE user_id=? AND event_id=?",
                (user_id, identifier),
            ).fetchone()
            if linked:
                from datetime import datetime
                from zoneinfo import ZoneInfo

                previous = WorkspaceRecord.model_validate_json(row["payload"])
                changes = {"reference": "Note " + linked["id"]}
                if record.scheduled_at != previous.scheduled_at and previous.detail.startswith("All day · "):
                    moment = datetime.fromisoformat(record.scheduled_at).astimezone(ZoneInfo(linked["zone"]))
                    if moment.time() == datetime.min.time():
                        changes["detail"] = f"All day · {moment.date()} · {linked['zone']}"
                    elif record.detail == previous.detail:
                        changes["detail"] = f"Timed · {linked['zone']}"
                record = validate_record(workspace, record.model_copy(update=changes))

        connection.execute("""
            UPDATE workspace_records
            SET payload = ?,
                revision = ?,
                updated_at = ?
            WHERE user_id = ?
                AND workspace = ?
                AND id = ?
        """, (
            record.model_dump_json(),
            revision,
            now,
            user_id,
            workspace,
            identifier,
        ))

        return {
            **record.model_dump(),
            "id": identifier,
            "workspace": workspace,
            "revision": revision,
            "created_at": row["created_at"],
            "updated_at": now,
        }


def delete_record(
    user_id: int,
    workspace: str,
    identifier: str,
    expected_revision: int,
    path: Path = DATABASE_PATH,
):
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT revision
            FROM workspace_records
            WHERE user_id = ?
                AND workspace = ?
                AND id = ?
        """, (
            user_id,
            workspace,
            identifier,
        )).fetchone()

        if row is None:
            raise RecordNotFound()

        if row["revision"] != expected_revision:
            raise RecordConflict()

        connection.execute("""
            DELETE FROM workspace_records
            WHERE user_id = ?
                AND workspace = ?
                AND id = ?
        """, (
            user_id,
            workspace,
            identifier,
        ))

    return {"deleted": True}


def workspace_summary(
    user_id: int,
    path: Path = DATABASE_PATH,
):
    totals = {
        workspace: 0 for workspace in STATUSES
    }

    statuses = {
        workspace: {
            status: 0 for status in values
        }
        for workspace, values in STATUSES.items()
    }

    with connect(path) as connection:
        connection.execute("BEGIN")

        rows = connection.execute("""
            SELECT workspace,
                   json_extract(payload, '$.status') AS status,
                   COUNT(*) AS total
            FROM workspace_records
            WHERE user_id = ?
            GROUP BY workspace, status
        """, (user_id,)).fetchall()

        for row in rows:
            workspace = row["workspace"]
            status = row["status"]

            if status not in statuses[workspace]:
                raise ValueError("Invalid stored status")

            totals[workspace] += row["total"]
            statuses[workspace][status] = row["total"]

        memory_bytes = connection.execute("""
            SELECT COALESCE(
                SUM(length(CAST(payload AS BLOB))), 0
            )
            FROM workspace_records
            WHERE user_id = ?
            AND workspace = 'memory'
        """, (user_id,)).fetchone()[0]

        conversations = connection.execute("""
            SELECT COUNT(*)
            FROM conversations
            WHERE user_id = ?
        """, (user_id,)).fetchone()[0]

        page_count = connection.execute(
            "PRAGMA page_count"
        ).fetchone()[0]

        page_size = connection.execute(
            "PRAGMA page_size"
        ).fetchone()[0]

        categories = {
            "discovered_jobs": {
                "job_sources",
                "job_listings",
                "job_import_references",
                "discovery_provider_throttle",
            },
            "documents": {
                "resume_versions",
                "application_documents",
            },
            "conversations": {
                "conversations",
                "conversation_turns",
            },
            "workspaces": {
                "workspace_records",
                "workspace_audit_events",
                "job_application_links",
            },
            "workflows": {
                "workflow_runs",
                "workflow_steps",
                "workflow_events",
            },
            "career_profile": {
                "career_profiles",
                "career_audit_events",
            },
        }

        breakdown = None

        try:
            allocation = connection.execute("""
                SELECT name, SUM(pgsize) AS bytes
                FROM dbstat
                GROUP BY name
            """).fetchall()
        except sqlite3.OperationalError:
            allocation = None

        if allocation is not None:
            objects = {
                row["name"]: row["tbl_name"]
                for row in connection.execute("""
                    SELECT name, tbl_name
                    FROM sqlite_master
                    WHERE type IN ('table', 'index')
                """)
            }

            breakdown = {
                category: 0 for category in categories
            }
            breakdown["system_and_other"] = 0

            for row in allocation:
                table = objects.get(
                    row["name"], row["name"],
                )

                category = next(
                    (
                        key
                        for key, names in categories.items()
                        if table in names
                    ),
                    "system_and_other",
                )

                breakdown[category] += row["bytes"]

            remaining = (
                page_count * page_size
                - sum(breakdown.values())
            )

            if remaining >= 0:
                breakdown["unused_and_overhead"] = remaining
            else:
                breakdown = None

    return {
        "counts": totals,
        "statuses": statuses,
        "storage": {
            "allocation_breakdown": breakdown,
            "memory_payload_bytes": memory_bytes,
            "conversation_count": conversations,
            "database_page_bytes": page_count * page_size,
        },
    }
