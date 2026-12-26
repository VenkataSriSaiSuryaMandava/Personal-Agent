"""Additive Owner Notes memory schema.

All installation statements execute inside the existing
caller-owned migration transaction.

No external calls or provider processing.
"""

import unicodedata


def category_key(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", value)
        .casefold().split()
    )


def install_schema(connection):
    if not connection.in_transaction:
        raise RuntimeError("Migration transaction required")

    statements = (
        """
        CREATE UNIQUE INDEX idx_owner_notes_identity
        ON owner_notes(user_id, id)
        """,
        """
        CREATE TABLE note_conversations (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL
                REFERENCES users(id) ON DELETE CASCADE,
            mode TEXT NOT NULL
                CHECK(mode IN ('capture', 'recall')),
            title TEXT NOT NULL
                CHECK(length(title) BETWEEN 1 AND 160),
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0
                CHECK(archived IN (0, 1)),
            UNIQUE(user_id, id)
        )
        """,
        """
        CREATE TABLE note_messages (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            conversation_id TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK(sequence >= 1),
            role TEXT NOT NULL
                CHECK(role IN ('user', 'assistant')),
            body TEXT NOT NULL
                CHECK(length(body) BETWEEN 1 AND 32000),
            created_at INTEGER NOT NULL,
            FOREIGN KEY(user_id, conversation_id)
                REFERENCES note_conversations(user_id, id)
                ON DELETE CASCADE,
            UNIQUE(user_id, id),
            UNIQUE(user_id, conversation_id, sequence)
        )
        """,
        """
        CREATE TABLE note_categories (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL
                REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL
                CHECK(length(name) BETWEEN 1 AND 120),
            normalized_name TEXT NOT NULL
                CHECK(length(normalized_name) BETWEEN 1 AND 240),
            UNIQUE(user_id, normalized_name),
            UNIQUE(user_id, id)
        )
        """,
        """
        CREATE TABLE note_category_links (
            user_id INTEGER NOT NULL,
            note_id TEXT NOT NULL,
            category_id INTEGER NOT NULL,
            PRIMARY KEY(user_id, note_id),
            FOREIGN KEY(user_id, note_id)
                REFERENCES owner_notes(user_id, id)
                ON DELETE CASCADE,
            FOREIGN KEY(user_id, category_id)
                REFERENCES note_categories(user_id, id)
                ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE note_tags (
            user_id INTEGER NOT NULL,
            note_id TEXT NOT NULL,
            tag TEXT NOT NULL
                CHECK(length(tag) BETWEEN 1 AND 120),
            PRIMARY KEY(user_id, note_id, tag),
            FOREIGN KEY(user_id, note_id)
                REFERENCES owner_notes(user_id, id)
                ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE note_relationships (
            user_id INTEGER NOT NULL,
            source_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK(length(kind) BETWEEN 1 AND 60),
            CHECK(source_id <> target_id),
            PRIMARY KEY(user_id, source_id, target_id, kind),
            FOREIGN KEY(user_id, source_id)
                REFERENCES owner_notes(user_id, id)
                ON DELETE CASCADE,
            FOREIGN KEY(user_id, target_id)
                REFERENCES owner_notes(user_id, id)
                ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE note_message_links (
            user_id INTEGER NOT NULL,
            note_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            PRIMARY KEY(user_id, note_id, message_id),
            FOREIGN KEY(user_id, note_id)
                REFERENCES owner_notes(user_id, id)
                ON DELETE CASCADE,
            FOREIGN KEY(user_id, message_id)
                REFERENCES note_messages(user_id, id)
                ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE note_versions (
            user_id INTEGER NOT NULL,
            note_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK(revision >= 1),
            body TEXT NOT NULL,
            category TEXT NOT NULL,
            pinned INTEGER NOT NULL,
            archived INTEGER NOT NULL,
            event_id TEXT,
            recorded_at INTEGER NOT NULL,
            PRIMARY KEY(user_id, note_id, revision),
            FOREIGN KEY(user_id, note_id)
                REFERENCES owner_notes(user_id, id)
                ON DELETE CASCADE
        )
        """,
        """
        CREATE INDEX idx_note_conversations_updated
        ON note_conversations(user_id, updated_at)
        """,
        """
        CREATE INDEX idx_note_relationships_target
        ON note_relationships(user_id, target_id)
        """,
        """
        CREATE INDEX idx_note_category_links_category
        ON note_category_links(user_id, category_id)
        """,
        """
        CREATE INDEX idx_note_message_links_message
        ON note_message_links(user_id, message_id)
        """,
        """
        CREATE TRIGGER note_version_before_update
        BEFORE UPDATE ON owner_notes
        WHEN NEW.revision > OLD.revision
        BEGIN
            INSERT INTO note_versions(
                user_id, note_id, revision, body,
                category, pinned, archived,
                event_id, recorded_at
            )
            VALUES(
                OLD.user_id, OLD.id, OLD.revision,
                OLD.body, OLD.category, OLD.pinned,
                OLD.archived, OLD.event_id,
                CAST(strftime('%s', 'now') AS INTEGER)
            );
        END
        """,
    )

    for statement in statements:
        connection.execute(statement)

    # Backfill categories without modifying existing notes.
    rows = connection.execute(
        "SELECT id, user_id, category FROM owner_notes"
    ).fetchall()

    for row in rows:
        note_id, owner, name = row

        display = " ".join(name.split()) or "General"
        key = category_key(display)

        connection.execute(
            """
            INSERT INTO note_categories(
                user_id, name, normalized_name
            )
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, normalized_name)
                DO NOTHING
            """,
            (owner, display, key),
        )

        category_id = connection.execute(
            """
            SELECT id FROM note_categories
            WHERE user_id=? AND normalized_name=?
            """,
            (owner, key),
        ).fetchone()[0]

        connection.execute(
            """
            INSERT INTO note_category_links(
                user_id, note_id, category_id
            )
            VALUES (?, ?, ?)
            """,
            (owner, note_id, category_id),
        )
