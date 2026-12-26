"""Persistent Notes services and API contracts."""

from uuid import uuid4

import pytest

from aegis.api.notes import Capture, save
from aegis.storage.database import connect
from aegis.storage.migrations import initialize_database
from aegis.storage import note_memory as memory
from aegis.storage.workspaces import (
    RecordConflict,
    RecordNotFound,
)


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "private" / "notes.db"

    initialize_database(path)

    with connect(path) as db:
        db.execute(
            "INSERT INTO users VALUES "
            "(1,'synthetic','dummy',1,1)"
        )

    return path


def create_note(path, text="Synthetic memory"):
    notes = save(
        1,
        Capture(text=text, zone="UTC"),
        path=path,
    )

    return next(
        note for note in notes
        if note["body"] == text
    )


def test_conversation_persistence(path):
    thread = memory.create_conversation(
        1, "capture", "Synthetic capture",
        path=path,
    )

    first = memory.append_message(
        1, thread["id"], "user", "First",
        path=path,
    )

    second = memory.append_message(
        1, thread["id"], "assistant", "Second",
        path=path,
    )

    assert first["sequence"] == 1
    assert second["sequence"] == 2

    initialize_database(path)

    result = memory.get_conversation(
        1, thread["id"], 2147483647,
        path=path,
    )

    assert [
        msg["body"] for msg in result["messages"]
    ] == ["First", "Second"]

    assert len(memory.list_conversations(
        1, "capture", path=path
    )) == 1

    assert not memory.list_conversations(
        1, "recall", path=path
    )


def test_conversation_pagination(path):
    thread = memory.create_conversation(
        1, "recall", "Synthetic",
        path=path,
    )

    for index in range(105):
        memory.append_message(
            1, thread["id"], "user",
            f"Message {index}",
            path=path,
        )

    result = memory.get_conversation(
        1, thread["id"], 2147483647,
        path=path,
    )

    assert len(result["messages"]) == 100
    assert result["has_more"]
    assert result["before"] == 6

    older = memory.get_conversation(
        1, thread["id"], result["before"],
        path=path,
    )

    assert len(older["messages"]) == 5
    assert not older["has_more"]


def test_archived_conversation(path):
    thread = memory.create_conversation(
        1, "capture", "Synthetic",
        path=path,
    )

    memory.update_conversation(
        1, thread["id"], "Archived", True,
        path=path,
    )

    with pytest.raises(RecordConflict):
        memory.append_message(
            1, thread["id"], "user",
            "Denied", path=path,
        )


def test_conversation_deletion_preserves_memory(path):
    note = create_note(path)

    thread = memory.create_conversation(
        1, "capture", "Synthetic",
        path=path,
    )

    message = memory.append_message(
        1, thread["id"], "user",
        "Original information",
        path=path,
    )

    memory.link_message(
        1, note["id"], message["id"],
        path=path,
    )

    assert len(memory.memory_details(
        1, note["id"], path=path
    )["sources"]) == 1

    memory.delete_conversation(
        1, thread["id"], path=path
    )

    result = memory.memory_details(
        1, note["id"], path=path
    )

    assert result["memory"]["body"] == note["body"]
    assert result["sources"] == []


def test_dynamic_categories(path):
    first = memory.create_category(
        1, "Food and Dining", path=path
    )

    second = memory.create_category(
        1, " FOOD   AND DINING ", path=path
    )

    assert first["id"] == second["id"]

    third = memory.create_category(
        1, "Travel", path=path
    )

    assert third["id"] != first["id"]

    assert len(memory.list_categories(
        1, path=path
    )) == 2


def test_existing_capture_syncs_category(path):
    note = create_note(path)

    categories = memory.list_categories(
        1, path=path
    )

    assert categories[0]["name"] == note["category"]
    assert categories[0]["memory_count"] == 1

    save(
        1,
        Capture(
            id=note["id"],
            revision=note["revision"],
            text="Edited synthetic memory",
            category="New category",
            zone="UTC",
        ),
        path=path,
    )

    categories = memory.list_categories(
        1, path=path
    )

    assert any(
        item["name"] == "New category"
        and item["memory_count"] == 1
        for item in categories
    )


def test_tags_and_relationships(path):
    first = create_note(path, "First memory")
    second = create_note(path, "Second memory")

    result = memory.replace_tags(
        1, first["id"],
        ["Career", "career", "Preparation"],
        path=path,
    )

    assert result == ["career", "preparation"]

    for _ in range(2):
        memory.add_relationship(
            1, first["id"], second["id"],
            "Related", path=path,
        )

    details = memory.memory_details(
        1, first["id"], path=path
    )

    assert len(details["relationships"]) == 1

    with pytest.raises(ValueError):
        memory.add_relationship(
            1, first["id"], first["id"],
            "Related", path=path,
        )

    with pytest.raises(RecordNotFound):
        memory.add_relationship(
            1, first["id"], str(uuid4()),
            "Related", path=path,
        )


def test_revision_safe_undo(path):
    note = create_note(path)

    edited, = save(
        1,
        Capture(
            id=note["id"],
            revision=1,
            text="Changed synthetic memory",
            category="Changed category",
            zone="UTC",
        ),
        path=path,
    )

    assert edited["revision"] == 2

    history = memory.versions(
        1, note["id"], path=path
    )

    assert history[0]["revision"] == 1

    with pytest.raises(RecordConflict):
        memory.restore_version(
            1, note["id"], 1, 1,
            path=path,
        )

    restored = memory.restore_version(
        1, note["id"], 1, 2,
        path=path,
    )

    assert restored["body"] == note["body"]
    assert restored["category"] == note["category"]
    assert restored["revision"] == 3

    assert [
        row["revision"]
        for row in memory.versions(
            1, note["id"], path=path
        )
    ] == [2, 1]


def test_owner_enforcement(path):
    with pytest.raises(ValueError):
        memory.create_conversation(
            2, "capture", "Denied",
            path=path,
        )

    with pytest.raises(ValueError):
        memory.list_categories(2, path=path)

    with pytest.raises(ValueError):
        memory.memory_details(
            2, str(uuid4()), path=path
        )


def test_memory_api(authenticated_environment):
    from fastapi.testclient import TestClient
    from aegis.main import app

    client = authenticated_environment[0]
    url = "/api/v1/workspaces/notes/memory"

    assert TestClient(app).get(
        url + "/categories"
    ).status_code in (401, 403)

    response = client.post(
        url + "/conversations",
        json={
            "mode": "capture",
            "title": "Synthetic API conversation",
        },
    )

    assert response.status_code == 200

    thread = response.json()["id"]
    endpoint = url + f"/conversations/{thread}/messages"

    assert client.post(
        endpoint,
        json={"body": "Synthetic capture"},
    ).status_code == 200

    assert client.post(
        endpoint,
        json={
            "body": "Forged",
            "role": "assistant",
        },
    ).status_code == 422

    result = client.get(
        url + f"/conversations/{thread}"
    )

    assert result.status_code == 200
    assert len(result.json()["messages"]) == 1


def test_public_runtime_denied(
    authenticated_environment, monkeypatch
):
    client = authenticated_environment[0]

    monkeypatch.setattr(
        "aegis.api.note_memory.public_runtime",
        lambda: True,
    )

    assert client.get(
        "/api/v1/workspaces/notes/memory/categories"
    ).status_code == 403


def test_category_rename_preserves_memories(path):
    note = create_note(path, "Synthetic category example")

    category = next(
        item for item in memory.list_categories(
            1, path=path
        )
        if item["name"] == note["category"]
    )

    renamed = memory.rename_category(
        1, category["id"], "Personal knowledge",
        path=path,
    )

    assert renamed["id"] == category["id"]
    assert renamed["name"] == "Personal knowledge"

    result = memory.memory_details(
        1, note["id"], path=path
    )["memory"]

    assert result["body"] == note["body"]
    assert result["category"] == "Personal knowledge"
    assert result["revision"] == note["revision"] + 1

    history = memory.versions(
        1, note["id"], path=path
    )

    assert history[0]["category"] == note["category"]


def test_category_rename_collision(path):
    first = memory.create_category(
        1, "First category", path=path
    )

    second = memory.create_category(
        1, "Second category", path=path
    )

    with pytest.raises(RecordConflict):
        memory.rename_category(
            1, first["id"], " SECOND CATEGORY ",
            path=path,
        )

    categories = memory.list_categories(
        1, path=path
    )

    assert {item["id"] for item in categories} == {
        first["id"], second["id"]
    }


def test_category_merge_preserves_note_identity(path):
    note = create_note(path, "Synthetic merge example")

    source = next(
        item for item in memory.list_categories(
            1, path=path
        )
        if item["name"] == note["category"]
    )

    target = memory.create_category(
        1, "Merged knowledge",
        path=path,
    )

    result = memory.merge_categories(
        1, source["id"], target["id"],
        path=path,
    )

    assert result["merged_memories"] == 1

    categories = memory.list_categories(
        1, path=path
    )

    assert len(categories) == 1
    assert categories[0]["id"] == target["id"]
    assert categories[0]["memory_count"] == 1

    current = memory.memory_details(
        1, note["id"], path=path
    )["memory"]

    assert current["id"] == note["id"]
    assert current["body"] == note["body"]
    assert current["category"] == "Merged knowledge"

    with connect(path) as db:
        assert not db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_invalid_category_operations(path):
    category = memory.create_category(
        1, "Synthetic", path=path
    )

    with pytest.raises(ValueError):
        memory.merge_categories(
            1, category["id"], category["id"],
            path=path,
        )

    with pytest.raises(RecordNotFound):
        memory.rename_category(
            1, category["id"] + 100,
            "Missing", path=path,
        )

    with pytest.raises(ValueError):
        memory.rename_category(
            2, category["id"],
            "Denied", path=path,
        )


def test_category_management_api(authenticated_environment):
    client = authenticated_environment[0]
    url = "/api/v1/workspaces/notes/memory/categories"

    first = client.post(
        url, json={"name": "API category one"}
    )

    assert first.status_code == 200

    second = client.post(
        url, json={"name": "API category two"}
    )

    assert second.status_code == 200

    first_id = first.json()["id"]
    second_id = second.json()["id"]

    renamed = client.patch(
        f"{url}/{first_id}",
        json={"name": "API renamed category"},
    )

    assert renamed.status_code == 200

    merged = client.post(
        f"{url}/{first_id}/merge",
        json={"target_id": second_id},
    )

    assert merged.status_code == 200
