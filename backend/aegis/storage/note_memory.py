"""Persistent Owner-only Notes memory operations.

No provider calls or external actions.
All mutations use explicit write transactions.
"""

import time
from uuid import UUID, uuid4

from aegis.storage.database import connect
from aegis.storage.notes_schema import category_key
from aegis.storage.workspaces import (
    RecordConflict,
    RecordNotFound,
)


def require_owner(owner):
    if type(owner) is not int or owner != 1:
        raise ValueError("Owner required")


def identifier(value):
    try:
        if str(UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid identifier") from None
    return value


def clean(value, maximum):
    if type(value) is not str:
        raise ValueError("Invalid text")
    result = value.strip()
    if not result or len(result) > maximum:
        raise ValueError("Invalid text length")
    if "\x00" in result:
        raise ValueError("Invalid text")
    return result


def note_row(db, owner, note_id):
    identifier(note_id)

    row = db.execute(
        """
        SELECT * FROM owner_notes
        WHERE user_id=? AND id=?
        """,
        (owner, note_id),
    ).fetchone()

    if row is None:
        raise RecordNotFound()

    return row


def conversation_row(db, owner, thread_id):
    identifier(thread_id)

    row = db.execute(
        """
        SELECT * FROM note_conversations
        WHERE user_id=? AND id=?
        """,
        (owner, thread_id),
    ).fetchone()

    if row is None:
        raise RecordNotFound()

    return row


def create_conversation(owner, mode, title, *, path):
    require_owner(owner)

    if mode not in ("capture", "recall"):
        raise ValueError("Invalid mode")

    title = clean(title, 160)
    thread_id = str(uuid4())
    now = int(time.time())

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        db.execute(
            """
            INSERT INTO note_conversations(
                id,user_id,mode,title,
                created_at,updated_at,archived
            )
            VALUES(?,?,?,?,?,?,0)
            """,
            (
                thread_id, owner, mode,
                title, now, now,
            ),
        )

        return dict(
            conversation_row(db, owner, thread_id)
        )


def list_conversations(owner, mode, *, path):
    require_owner(owner)

    if mode not in ("capture", "recall"):
        raise ValueError("Invalid mode")

    with connect(path) as db:
        return [
            dict(row)
            for row in db.execute(
                """
                SELECT *
                FROM note_conversations
                WHERE user_id=? AND mode=?
                ORDER BY archived ASC,
                         updated_at DESC,
                         id DESC
                LIMIT 200
                """,
                (owner, mode),
            )
        ]


def get_conversation(owner, thread_id, before, *, path):
    require_owner(owner)

    if type(before) is not int or not 1 <= before <= 2147483647:
        raise ValueError("Invalid message cursor")

    with connect(path) as db:
        thread = dict(
            conversation_row(db, owner, thread_id)
        )

        messages = [
            dict(row)
            for row in db.execute(
                """
                SELECT *
                FROM note_messages
                WHERE user_id=?
                  AND conversation_id=?
                  AND sequence<?
                ORDER BY sequence DESC
                LIMIT 101
                """,
                (owner, thread_id, before),
            )
        ]

        has_more = len(messages) > 100
        messages = messages[:100]
        messages.reverse()

        return {
            "conversation": thread,
            "messages": messages,
            "has_more": has_more,
            "before": (
                messages[0]["sequence"]
                if has_more else None
            ),
        }


def append_message(owner, thread_id, role, body, *, path):
    require_owner(owner)

    if role not in ("user", "assistant"):
        raise ValueError("Invalid role")

    body = clean(body, 32000)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        thread = conversation_row(
            db, owner, thread_id
        )

        if thread["archived"]:
            raise RecordConflict()

        sequence = db.execute(
            """
            SELECT COALESCE(MAX(sequence),0)+1
            FROM note_messages
            WHERE user_id=? AND conversation_id=?
            """,
            (owner, thread_id),
        ).fetchone()[0]

        message_id = str(uuid4())
        now = int(time.time())

        db.execute(
            """
            INSERT INTO note_messages(
                id,user_id,conversation_id,
                sequence,role,body,created_at
            )
            VALUES(?,?,?,?,?,?,?)
            """,
            (
                message_id, owner, thread_id,
                sequence, role, body, now,
            ),
        )

        db.execute(
            """
            UPDATE note_conversations
            SET updated_at=?
            WHERE user_id=? AND id=?
            """,
            (now, owner, thread_id),
        )

        return dict(db.execute(
            """
            SELECT * FROM note_messages
            WHERE user_id=? AND id=?
            """,
            (owner, message_id),
        ).fetchone())


def update_conversation(
    owner, thread_id, title, archived, *, path
):
    require_owner(owner)

    title = clean(title, 160)

    if type(archived) is not bool:
        raise ValueError("Invalid archive state")

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        conversation_row(db, owner, thread_id)

        db.execute(
            """
            UPDATE note_conversations
            SET title=?,archived=?,updated_at=?
            WHERE user_id=? AND id=?
            """,
            (
                title, int(archived),
                int(time.time()),
                owner, thread_id,
            ),
        )

        return dict(
            conversation_row(db, owner, thread_id)
        )


def delete_conversation(owner, thread_id, *, path):
    require_owner(owner)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        conversation_row(db, owner, thread_id)

        # Message links are removed by FK cascades.
        # Extracted memories are intentionally preserved.
        db.execute(
            """
            DELETE FROM note_conversations
            WHERE user_id=? AND id=?
            """,
            (owner, thread_id),
        )

        return {"deleted": True}


def ensure_category(db, owner, name):
    require_owner(owner)

    display = " ".join(clean(name, 120).split())
    key = category_key(display)

    if not key or len(key) > 240:
        raise ValueError("Invalid category")

    db.execute(
        """
        INSERT INTO note_categories(
            user_id,name,normalized_name
        )
        VALUES(?,?,?)
        ON CONFLICT(user_id,normalized_name)
        DO NOTHING
        """,
        (owner, display, key),
    )

    return db.execute(
        """
        SELECT * FROM note_categories
        WHERE user_id=? AND normalized_name=?
        """,
        (owner, key),
    ).fetchone()


def sync_category(db, owner, note_id, name):
    category = ensure_category(db, owner, name)

    db.execute(
        """
        INSERT INTO note_category_links(
            user_id,note_id,category_id
        )
        VALUES(?,?,?)
        ON CONFLICT(user_id,note_id)
        DO UPDATE SET category_id=excluded.category_id
        """,
        (owner, note_id, category["id"]),
    )

    return category


def list_categories(owner, *, path):
    require_owner(owner)

    with connect(path) as db:
        return [
            dict(row)
            for row in db.execute(
                """
                SELECT c.id,c.name,c.normalized_name,
                       COUNT(l.note_id) AS memory_count
                FROM note_categories c
                LEFT JOIN note_category_links l
                  ON l.user_id=c.user_id
                 AND l.category_id=c.id
                WHERE c.user_id=?
                GROUP BY c.id
                ORDER BY c.name COLLATE NOCASE
                """,
                (owner,),
            )
        ]


def create_category(owner, name, *, path):
    require_owner(owner)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        return dict(
            ensure_category(db, owner, name)
        )


def replace_tags(owner, note_id, tags, *, path):
    require_owner(owner)

    if type(tags) is not list or len(tags) > 30:
        raise ValueError("Invalid tags")

    normalized = sorted({
        category_key(clean(tag, 120))
        for tag in tags
    })

    if any(
        not tag or len(tag) > 120
        for tag in normalized
    ):
        raise ValueError("Invalid tag")

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        note_row(db, owner, note_id)

        db.execute(
            """
            DELETE FROM note_tags
            WHERE user_id=? AND note_id=?
            """,
            (owner, note_id),
        )

        db.executemany(
            """
            INSERT INTO note_tags(
                user_id,note_id,tag
            )
            VALUES(?,?,?)
            """,
            [
                (owner, note_id, tag)
                for tag in normalized
            ],
        )

        return normalized


def add_relationship(
    owner, source_id, target_id, kind, *, path
):
    require_owner(owner)

    if source_id == target_id:
        raise ValueError("Self relationship")

    kind = category_key(clean(kind, 60))

    if len(kind) > 60:
        raise ValueError("Invalid relationship")

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        note_row(db, owner, source_id)
        note_row(db, owner, target_id)

        db.execute(
            """
            INSERT INTO note_relationships(
                user_id,source_id,target_id,kind
            )
            VALUES(?,?,?,?)
            ON CONFLICT DO NOTHING
            """,
            (owner, source_id, target_id, kind),
        )

        return {"linked": True}


def link_message(owner, note_id, message_id, *, path):
    require_owner(owner)
    identifier(message_id)

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        note_row(db, owner, note_id)

        message = db.execute(
            """
            SELECT id FROM note_messages
            WHERE user_id=? AND id=?
            """,
            (owner, message_id),
        ).fetchone()

        if not message:
            raise RecordNotFound()

        db.execute(
            """
            INSERT INTO note_message_links(
                user_id,note_id,message_id
            )
            VALUES(?,?,?)
            ON CONFLICT DO NOTHING
            """,
            (owner, note_id, message_id),
        )

        return {"linked": True}


def memory_details(owner, note_id, *, path):
    require_owner(owner)

    with connect(path) as db:
        note = dict(note_row(db, owner, note_id))

        tags = [
            row[0]
            for row in db.execute(
                """
                SELECT tag FROM note_tags
                WHERE user_id=? AND note_id=?
                ORDER BY tag
                """,
                (owner, note_id),
            )
        ]

        relationships = [
            dict(row)
            for row in db.execute(
                """
                SELECT source_id,target_id,kind
                FROM note_relationships
                WHERE user_id=?
                  AND (source_id=? OR target_id=?)
                """,
                (owner, note_id, note_id),
            )
        ]

        sources = [
            dict(row)
            for row in db.execute(
                """
                SELECT m.id,m.conversation_id,
                       m.sequence,m.role
                FROM note_message_links l
                JOIN note_messages m
                  ON m.user_id=l.user_id
                 AND m.id=l.message_id
                WHERE l.user_id=? AND l.note_id=?
                """,
                (owner, note_id),
            )
        ]

        return {
            "memory": note,
            "tags": tags,
            "relationships": relationships,
            "sources": sources,
        }


def versions(owner, note_id, *, path):
    require_owner(owner)

    with connect(path) as db:
        note_row(db, owner, note_id)

        return [
            dict(row)
            for row in db.execute(
                """
                SELECT *
                FROM note_versions
                WHERE user_id=? AND note_id=?
                ORDER BY revision DESC
                LIMIT 100
                """,
                (owner, note_id),
            )
        ]


def restore_version(
    owner, note_id, revision, expected_revision, *, path
):
    require_owner(owner)

    if (
        type(revision) is not int
        or type(expected_revision) is not int
        or revision < 1
        or expected_revision < 1
    ):
        raise ValueError("Invalid revision")

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        current = note_row(db, owner, note_id)

        if current["revision"] != expected_revision:
            raise RecordConflict()

        previous = db.execute(
            """
            SELECT * FROM note_versions
            WHERE user_id=? AND note_id=? AND revision=?
            """,
            (owner, note_id, revision),
        ).fetchone()

        if previous is None:
            raise RecordNotFound()

        # Do not restore stale or deleted Calendar links.
        # Full Calendar-aware undo is a separate feature.
        if current["event_id"] or previous["event_id"]:
            raise RecordConflict()

        db.execute(
            """
            UPDATE owner_notes
            SET body=?,category=?,pinned=?,archived=?,
                revision=revision+1
            WHERE user_id=? AND id=? AND revision=?
            """,
            (
                previous["body"],
                previous["category"],
                previous["pinned"],
                previous["archived"],
                owner, note_id, expected_revision,
            ),
        )

        sync_category(
            db, owner, note_id, previous["category"]
        )

        return dict(
            note_row(db, owner, note_id)
        )


def category_row(db, owner, category_id):
    if type(category_id) is not int or category_id < 1:
        raise ValueError("Invalid category")

    row = db.execute(
        """
        SELECT * FROM note_categories
        WHERE user_id=? AND id=?
        """,
        (owner, category_id),
    ).fetchone()

    if row is None:
        raise RecordNotFound()

    return row


def rename_category(owner, category_id, name, *, path):
    require_owner(owner)

    # Existing Notes edits accept up to 60 characters.
    # Keep the category registry compatible with them.
    display = " ".join(clean(name, 60).split())
    key = category_key(display)

    if not key or len(key) > 240:
        raise ValueError("Invalid category")

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        current = category_row(
            db, owner, category_id
        )

        if current["name"] == display:
            return dict(current)

        duplicate = db.execute(
            """
            SELECT id FROM note_categories
            WHERE user_id=? AND normalized_name=?
              AND id<>?
            """,
            (owner, key, category_id),
        ).fetchone()

        if duplicate:
            raise RecordConflict()

        db.execute(
            """
            UPDATE note_categories
            SET name=?, normalized_name=?
            WHERE user_id=? AND id=?
            """,
            (display, key, owner, category_id),
        )

        # Revision increments preserve the existing
        # note body and category in version history.
        db.execute(
            """
            UPDATE owner_notes
            SET category=?, revision=revision+1
            WHERE user_id=?
              AND id IN (
                SELECT note_id
                FROM note_category_links
                WHERE user_id=? AND category_id=?
              )
              AND category<>?
            """,
            (
                display, owner, owner,
                category_id, display,
            ),
        )

        return dict(
            category_row(db, owner, category_id)
        )


def merge_categories(
    owner, source_id, target_id, *, path
):
    require_owner(owner)

    if source_id == target_id:
        raise ValueError("Cannot merge same category")

    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")

        category_row(db, owner, source_id)

        target = category_row(
            db, owner, target_id
        )

        count = db.execute(
            """
            SELECT COUNT(*)
            FROM note_category_links
            WHERE user_id=? AND category_id=?
            """,
            (owner, source_id),
        ).fetchone()[0]

        db.execute(
            """
            UPDATE owner_notes
            SET category=?, revision=revision+1
            WHERE user_id=?
              AND id IN (
                SELECT note_id
                FROM note_category_links
                WHERE user_id=? AND category_id=?
              )
              AND category<>?
            """,
            (
                target["name"], owner, owner,
                source_id, target["name"],
            ),
        )

        db.execute(
            """
            UPDATE note_category_links
            SET category_id=?
            WHERE user_id=? AND category_id=?
            """,
            (target_id, owner, source_id),
        )

        db.execute(
            """
            DELETE FROM note_categories
            WHERE user_id=? AND id=?
            """,
            (owner, source_id),
        )

        return {
            "category": dict(target),
            "merged_memories": count,
        }
