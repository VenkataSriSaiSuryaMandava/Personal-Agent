"""Isolated migration and memory integrity tests."""

import sqlite3

import pytest

from notes_migration_helpers import remove_schema_18

from aegis.storage.database import connect
from aegis.storage.migrations import initialize_database
from aegis.storage.notes_schema import category_key


def make_database(tmp_path):
    path = tmp_path / "private" / "notes.db"
    initialize_database(path)

    with connect(path) as db:
        db.execute(
            "INSERT INTO users VALUES (1,'owner','dummy',1,1)"
        )

    return path


def insert_note(db, identifier, owner, category="Career"):
    db.execute(
        """
        INSERT INTO owner_notes(
            id,user_id,original,body,category,created,zone
        )
        VALUES(?,?,?,?,?,?,?)
        """,
        (
            identifier, owner, "Original synthetic note",
            "Synthetic memory", category,
            "2026-12-25T12:00:00+00:00", "UTC",
        ),
    )


def test_foundation_schema(tmp_path):
    path = make_database(tmp_path)

    with connect(path) as db:
        assert db.execute(
            "PRAGMA user_version"
        ).fetchone()[0] == 18

        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table'"
            )
        }

        assert {
            "owner_notes", "note_conversations",
            "note_messages", "note_categories",
            "note_category_links", "note_tags",
            "note_relationships", "note_message_links",
            "note_versions",
        }.issubset(tables)

        assert not db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    initialize_database(path)


def test_category_normalization():
    assert category_key("  Job   Interviews ") == (
        "job interviews"
    )
    assert category_key("Ｃａｒｅｅｒ") == "career"


def test_persistent_conversation(tmp_path):
    path = make_database(tmp_path)

    with connect(path) as db:
        db.execute(
            """
            INSERT INTO note_conversations
            VALUES ('thread',1,'capture','Synthetic',1,1,0)
            """
        )

        db.execute(
            """
            INSERT INTO note_messages
            VALUES ('msg',1,'thread',1,'user','Example',1)
            """
        )

    initialize_database(path)

    with connect(path) as db:
        assert db.execute(
            "SELECT body FROM note_messages WHERE id='msg'"
        ).fetchone()[0] == "Example"

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO note_messages
                VALUES ('wrong',2,'thread',2,'user','Denied',1)
                """
            )


def test_cross_owner_links_rejected(tmp_path):
    path = make_database(tmp_path)

    with connect(path) as db:
        insert_note(db, "a", 1)
        insert_note(db, "b", 1)

        # The private database must remain single-Owner.
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO users VALUES (2,'guest','dummy',1,1)"
            )

        with pytest.raises(sqlite3.IntegrityError):
            insert_note(db, "invalid", 2)

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO note_relationships
                VALUES (2,'a','b','related')
                """
            )

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO note_tags
                VALUES (2,'a','invalid')
                """
            )

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO note_categories
                    (user_id,name,normalized_name)
                VALUES (2,'Career','career')
                """
            )

        db.execute(
            """
            INSERT INTO note_categories
                (user_id,name,normalized_name)
            VALUES (1,'Career','career')
            """
        )

        category_id = db.execute(
            "SELECT id FROM note_categories WHERE user_id=1"
        ).fetchone()[0]

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO note_category_links
                VALUES (2,'a',?)
                """,
                (category_id,),
            )

        # Valid Owner relationships must still work.
        db.execute(
            """
            INSERT INTO note_relationships
            VALUES (1,'a','b','related')
            """
        )

        assert db.execute(
            "SELECT count(*) FROM note_relationships"
        ).fetchone()[0] == 1

        assert not db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_version_history(tmp_path):
    path = make_database(tmp_path)

    with connect(path) as db:
        insert_note(db, "a", 1)

        db.execute(
            """
            UPDATE owner_notes
            SET body='Revised',revision=2
            WHERE id='a'
            """
        )

        row = db.execute(
            """
            SELECT body,revision FROM note_versions
            WHERE user_id=1 AND note_id='a'
            """
        ).fetchone()

        assert tuple(row) == ("Synthetic memory", 1)

        db.execute(
            "DELETE FROM owner_notes WHERE id='a'"
        )

        assert db.execute(
            "SELECT count(*) FROM note_versions"
        ).fetchone()[0] == 0


def test_transaction_rollback(tmp_path):
    path = make_database(tmp_path)

    with connect(path) as db:
        insert_note(db, "a", 1)

    with pytest.raises(RuntimeError):
        with connect(path) as db:
            db.execute(
                """
                UPDATE owner_notes
                SET body='Rollback',revision=2
                WHERE id='a'
                """
            )
            raise RuntimeError("Synthetic rollback")

    with connect(path) as db:
        assert db.execute(
            "SELECT revision FROM owner_notes WHERE id='a'"
        ).fetchone()[0] == 1

        assert db.execute(
            "SELECT count(*) FROM note_versions"
        ).fetchone()[0] == 0


def test_existing_notes_migration(tmp_path):
    path = make_database(tmp_path)

    # Construct an isolated version-17 database from
    # the unchanged version-17 Notes table.
    with connect(path) as db:
        remove_schema_18(db)

        insert_note(db, "a", 1, "Career")
        insert_note(db, "b", 1, "career")
        insert_note(db, "c", 1, "Food")

        db.execute("PRAGMA user_version=17")

        original = [
            tuple(row) for row in db.execute(
                "SELECT * FROM owner_notes ORDER BY id"
            )
        ]

    initialize_database(path)

    with connect(path) as db:
        migrated = [
            tuple(row) for row in db.execute(
                "SELECT * FROM owner_notes ORDER BY id"
            )
        ]

        assert migrated == original

        assert db.execute(
            "SELECT count(*) FROM note_categories"
        ).fetchone()[0] == 2

        assert db.execute(
            "SELECT count(*) FROM note_category_links"
        ).fetchone()[0] == 3

        assert not db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"
