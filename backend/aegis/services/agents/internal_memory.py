"""Bounded local recall over authoritative Owner records."""

import os
import json
from datetime import datetime

from aegis.distributed.context_host import invoke
from aegis.distributed.context_mcp import assemble
from aegis.distributed.memory_engine import (
    keywords,
    encode,
)
from aegis.distributed.memory_host import rank
from aegis.storage.workspaces import serialize
from aegis.services.note_titles import note_title

from aegis.services.agents.permissions import (
    CapabilityDenied,
    authorize_local_capability,
)
from aegis.storage.database import connect
from aegis.storage.settings import load_settings, _read_settings


MAX_PER_CATEGORY = 20

WORKSPACES = (
    "tasks", "jobs", "calendar", "research",
    "coding", "browser", "memory",
)


def authorize(user_id, path):
    # The private database permits exactly one Owner.
    if (
        type(user_id) is not int
        or user_id != 1
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
    ):
        raise CapabilityDenied("Owner required")

    authorize_local_capability(
        "memory.context",
        scoped_grant=True,
        emergency_stop=load_settings(path).settings.emergency_stop,
    )


def note_timestamp(value):
    """Convert the stored creation time to Unix seconds."""
    timestamp = datetime.fromisoformat(value)

    if timestamp.tzinfo is None:
        raise ValueError("Missing Notes timezone")

    return max(0, int(timestamp.timestamp()))


def note_candidate(db, row):
    """Build bounded local context from authoritative Notes."""
    tags = [
        item[0]
        for item in db.execute(
            """
            SELECT tag FROM note_tags
            WHERE user_id=? AND note_id=?
            ORDER BY tag
            LIMIT 30
            """,
            (row["user_id"], row["id"]),
        )
    ]

    # Category and body are authoritative.
    # Original input may contain unrelated information.
    content = " ".join(
        [
            row["category"],
            row["body"],
            row["created"],
            row["zone"],
            *tags,
        ]
    )

    return {
        "source": "notes",
        "id": row["id"],
        "revision": row["revision"],
        # Notes currently has creation time, not an
        # independent modification timestamp.
        "updated_at": note_timestamp(row["created"]),
        "title": note_title(
            row["body"], row["category"]
        )[:160],
        "content": content[:1800],
    }


def snapshot(user_id, path):
    authorize(user_id, path)

    categories = {
        "working": [],
        "episodic": [],
        "procedural": [],
        "operational": [],
        "explicit": [],
    }

    with connect(path) as db:
        db.execute("BEGIN")

        for workspace in WORKSPACES:
            rows = db.execute("""
                SELECT id, revision, updated_at,
                       json_extract(payload, '$.status') AS status
                FROM workspace_records
                WHERE user_id = ? AND workspace = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
            """, (
                user_id, workspace, MAX_PER_CATEGORY,
            )).fetchall()

            for row in rows:
                item = {
                    "source": workspace,
                    "id": row["id"],
                    "revision": row["revision"],
                    "status": row["status"],
                    "updated_at": row["updated_at"],
                }

                if workspace == "memory":
                    if row["status"] == "active":
                        categories["explicit"].append(item)
                elif row["status"] in {
                    "completed", "rejected", "withdrawn",
                    "archived", "cancelled",
                }:
                    categories["episodic"].append(item)
                else:
                    categories["working"].append(item)

        notes = db.execute(
            """
            SELECT id,revision,created
            FROM owner_notes
            WHERE user_id=? AND archived=0
            ORDER BY created DESC,id DESC
            LIMIT ?
            """,
            (user_id, MAX_PER_CATEGORY),
        ).fetchall()

        for row in notes:
            categories["explicit"].append({
                "source": "notes",
                "id": row["id"],
                "revision": row["revision"],
                "status": "active",
                "updated_at": note_timestamp(
                    row["created"]
                ),
            })

        conversations = []

        if _read_settings(db).settings.retain_conversations is True:
            conversations = db.execute("""
                SELECT id, updated_at
                FROM conversations
                WHERE user_id = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
            """, (user_id, MAX_PER_CATEGORY)).fetchall()

        for row in conversations:
            categories["episodic"].append({
                "source": "conversation",
                "id": row["id"],
                "updated_at": row["updated_at"],
            })

        workflows = db.execute("""
            SELECT id, workflow_type, status,
                   revision, updated_at
            FROM workflow_runs
            WHERE user_id = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
        """, (user_id, MAX_PER_CATEGORY)).fetchall()

        for row in workflows:
            item = {
                "source": "workflow",
                "id": row["id"],
                "kind": row["workflow_type"],
                "status": row["status"],
                "revision": row["revision"],
                "updated_at": row["updated_at"],
            }

            category = (
                "procedural"
                if row["status"] == "completed"
                else "operational"
            )

            categories[category].append(item)

    authorize(user_id, path)

    if load_settings(path).settings.retain_conversations is not True:
        categories["episodic"] = [
            item for item in categories["episodic"]
            if item["source"] != "conversation"
        ]

    for key, items in categories.items():
        categories[key] = sorted(
            items,
            key=lambda row: (row["updated_at"], row["id"]),
            reverse=True,
        )[:MAX_PER_CATEGORY]

    return {
        "categories": categories,
        "counts": {
            key: len(items)
            for key, items in categories.items()
        },
        "limit_per_category": MAX_PER_CATEGORY,
        "local_only": True,
    }


MAX_CANDIDATES_PER_WORKSPACE = 100
MAX_CONVERSATIONS = 30
MAX_TURNS_PER_CONVERSATION = 8
MAX_RECALL_RESULTS = 8
MAX_CONTEXT_CHARS = 4000
MAX_CONTEXT_BYTES = 16000

def clipped(value, limit):
    return value[:limit] if isinstance(value, str) else ""


def empty_recall():
    return {
        "matches": [],
        "input_bytes": 0,
        "serialized_bytes": 0,
        "local_only": True,
    }


def workspace_content(record):
    return " ".join(
        str(record[key])
        for key in ("detail", "notes", "status")
        if record.get(key)
    )


def conversation_content(db, identifier):
    turns = db.execute("""
        SELECT user_message
        FROM conversation_turns
        WHERE conversation_id = ?
        ORDER BY id DESC
        LIMIT ?
    """, (
        identifier,
        MAX_TURNS_PER_CONVERSATION,
    )).fetchall()

    return " ".join(
        clipped(row["user_message"], 500)
        for row in reversed(turns)
    )


def verify_selected(user_id, selected, path):
    authorize(user_id, path)

    with connect(path) as db:
        db.execute("BEGIN")

        retain = _read_settings(
            db,
        ).settings.retain_conversations

        for item in selected:
            if item["source"] == "conversation":
                if retain is not True:
                    raise CapabilityDenied(
                        "Conversation retention disabled"
                    )

                row = db.execute("""
                    SELECT id, title, updated_at
                    FROM conversations
                    WHERE user_id = ? AND id = ?
                """, (
                    user_id, item["id"],
                )).fetchone()

                if row is None:
                    raise LookupError("Memory changed")

                if (
                    row["updated_at"] != item["updated_at"]
                    or clipped(row["title"], 160)
                        != item["title"]
                    or clipped(
                        conversation_content(
                            db, item["id"],
                        ), 1800,
                    ) != item["content"]
                ):
                    raise LookupError("Memory changed")

            elif item["source"] == "notes":
                row = db.execute(
                    """
                    SELECT *
                    FROM owner_notes
                    WHERE user_id=? AND id=?
                      AND revision=? AND archived=0
                    """,
                    (
                        user_id, item["id"],
                        item["revision"],
                    ),
                ).fetchone()

                if row is None:
                    raise LookupError("Memory changed")

                expected = note_candidate(db, row)

                actual = {
                    key: item.get(key)
                    for key in expected
                }

                if actual != expected:
                    raise LookupError("Memory changed")

            else:
                row = db.execute("""
                    SELECT *
                    FROM workspace_records
                    WHERE user_id = ?
                    AND workspace = ?
                    AND id = ?
                    AND revision = ?
                """, (
                    user_id,
                    item["source"],
                    item["id"],
                    item["revision"],
                )).fetchone()

                if row is None:
                    raise LookupError("Memory changed")

                record = serialize(row)

                if (
                    item["source"] == "memory"
                    and record["status"] != "active"
                ):
                    raise LookupError("Memory inactive")

                if (
                    clipped(record["title"], 160)
                        != item["title"]
                    or clipped(
                        workspace_content(record), 1800,
                    ) != item["content"]
                ):
                    raise LookupError("Memory changed")

    authorize(user_id, path)


def recall(
    user_id,
    query,
    limit=MAX_RECALL_RESULTS,
    *,
    path,
):
    authorize(user_id, path)

    if (
        type(query) is not str
        or not query.strip()
        or len(query) > 500
        or type(limit) is not int
        or not 1 <= limit <= MAX_RECALL_RESULTS
    ):
        raise ValueError("Invalid recall request")

    terms = keywords(query)

    if not terms:
        return empty_recall()

    candidates = []

    def add(
        source,
        identifier,
        revision,
        updated_at,
        title,
        content,
    ):
        title = clipped(title, 160)
        content = clipped(content, 1800)

        candidates.append({
            "source": source,
            "id": identifier,
            "revision": revision,
            "updated_at": updated_at,
            "title": title,
            "content": content,
        })

    with connect(path) as db:
        db.execute("BEGIN")

        retain = _read_settings(
            db,
        ).settings.retain_conversations

        for workspace in WORKSPACES:
            rows = db.execute("""
                SELECT *
                FROM workspace_records
                WHERE user_id = ? AND workspace = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
            """, (
                user_id,
                workspace,
                MAX_CANDIDATES_PER_WORKSPACE,
            )).fetchall()

            for row in rows:
                record = serialize(row)

                if (
                    workspace == "memory"
                    and record["status"] != "active"
                ):
                    continue

                add(
                    workspace,
                    record["id"],
                    record["revision"],
                    record["updated_at"],
                    record["title"],
                    workspace_content(record),
                )

        notes = db.execute(
            """
            SELECT *
            FROM owner_notes
            WHERE user_id=? AND archived=0
            ORDER BY pinned DESC,created DESC,id DESC
            LIMIT ?
            """,
            (user_id, MAX_CANDIDATES_PER_WORKSPACE),
        ).fetchall()

        for row in notes:
            candidates.append(
                note_candidate(db, row)
            )

        if retain is True:
            conversations = db.execute("""
                SELECT id, title, updated_at
                FROM conversations
                WHERE user_id = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
            """, (
                user_id,
                MAX_CONVERSATIONS,
            )).fetchall()

            for conversation in conversations:
                add(
                    "conversation",
                    conversation["id"],
                    None,
                    conversation["updated_at"],
                    conversation["title"],
                    conversation_content(
                        db, conversation["id"],
                    ),
                )

    authorize(user_id, path)

    selected = rank(
        query, candidates, limit,
    )

    if not selected:
        return empty_recall()

    arguments = {
        "message": encode(selected),
        "history": [],
    }

    expected = assemble(arguments)

    result = invoke(
        "memory-context",
        arguments,
    )

    if result != expected:
        raise RuntimeError("Invalid context result")

    verify_selected(user_id, selected, path)

    if any(
        item["source"] == "conversation"
        for item in selected
    ) and load_settings(
        path,
    ).settings.retain_conversations is not True:
        raise CapabilityDenied(
            "Conversation retention disabled"
        )

    return {
        "matches": selected,
        "input_bytes": result["input_bytes"],
        "serialized_bytes": result["serialized_bytes"],
        "local_only": True,
    }
