"""Dedicated Notes integration with bounded local memory."""

import pytest

from aegis.api.notes import Capture, save
from aegis.distributed.memory_engine import (
    MAX_CANDIDATES,
    select_candidates,
)
from aegis.services.agents import internal_memory
from aegis.services.agents.permissions import (
    CapabilityDenied,
)
from aegis.storage import note_memory
from aegis.storage.database import connect

from test_internal_memory import (
    enable,
    mock_context,
)
from test_workflow_engine import workflow_database


def prepare(monkeypatch):
    enable(monkeypatch)
    mock_context(monkeypatch)

    monkeypatch.setattr(
        internal_memory,
        "rank",
        select_candidates,
    )


def create_note(path, text):
    notes = save(
        1,
        Capture(text=text, zone="UTC"),
        path=path,
    )

    return next(
        note for note in notes
        if note["body"] == text
    )


def test_notes_in_shared_snapshot(
    workflow_database, monkeypatch
):
    path, _ = workflow_database
    prepare(monkeypatch)

    note = create_note(
        path,
        "Synthetic observatory preparation",
    )

    snapshot = internal_memory.snapshot(1, path)

    assert snapshot["local_only"] is True

    found = next(
        item
        for item in snapshot["categories"]["explicit"]
        if item["source"] == "notes"
    )

    assert found["id"] == note["id"]

    # Index responses must not disclose note bodies.
    assert "observatory preparation" not in str(snapshot)


def test_notes_in_shared_recall(
    workflow_database, monkeypatch
):
    path, _ = workflow_database
    prepare(monkeypatch)

    note = create_note(
        path,
        "Synthetic observatory preparation",
    )

    result = internal_memory.recall(
        1, "observatory preparation",
        path=path,
    )

    assert result["local_only"] is True

    match = next(
        item
        for item in result["matches"]
        if item["source"] == "notes"
    )

    assert match["id"] == note["id"]
    assert match["revision"] == note["revision"]
    assert "observatory preparation" in match["content"]
    assert result["input_bytes"] <= 16000


def test_notes_tags_are_searchable(
    workflow_database, monkeypatch
):
    path, _ = workflow_database
    prepare(monkeypatch)

    note = create_note(
        path,
        "Synthetic reference",
    )

    note_memory.replace_tags(
        1, note["id"],
        ["astronomy"],
        path=path,
    )

    result = internal_memory.recall(
        1, "astronomy", path=path
    )

    assert any(
        item["id"] == note["id"]
        and item["source"] == "notes"
        for item in result["matches"]
    )


def test_archived_notes_excluded(
    workflow_database, monkeypatch
):
    path, _ = workflow_database
    prepare(monkeypatch)

    note = create_note(
        path, "Synthetic astronomy reference"
    )

    with connect(path) as db:
        db.execute(
            """
            UPDATE owner_notes
            SET archived=1,revision=revision+1
            WHERE id=? AND user_id=1
            """,
            (note["id"],),
        )

    result = internal_memory.recall(
        1, "astronomy", path=path
    )

    assert all(
        item["id"] != note["id"]
        for item in result["matches"]
    )

    snapshot = internal_memory.snapshot(1, path)

    assert all(
        item["id"] != note["id"]
        for item in snapshot["categories"]["explicit"]
    )


@pytest.mark.parametrize(
    "change",
    ["archive", "delete", "edit", "tags"],
)
def test_stale_notes_rejected(
    workflow_database, monkeypatch, change
):
    path, _ = workflow_database
    prepare(monkeypatch)

    note = create_note(
        path, "Synthetic astronomy reference"
    )

    def rank_and_change(query, candidates, limit):
        selected = select_candidates(
            query, candidates, limit
        )

        assert any(
            item["id"] == note["id"]
            for item in selected
        )

        if change == "tags":
            note_memory.replace_tags(
                1, note["id"], ["changed"],
                path=path,
            )
            return selected

        with connect(path) as db:
            if change == "archive":
                db.execute(
                    """
                    UPDATE owner_notes
                    SET archived=1,revision=revision+1
                    WHERE id=?
                    """,
                    (note["id"],),
                )
            elif change == "delete":
                db.execute(
                    "DELETE FROM owner_notes WHERE id=?",
                    (note["id"],),
                )
            else:
                db.execute(
                    """
                    UPDATE owner_notes
                    SET body='Changed',revision=revision+1
                    WHERE id=?
                    """,
                    (note["id"],),
                )

        return selected

    monkeypatch.setattr(
        internal_memory,
        "rank",
        rank_and_change,
    )

    with pytest.raises(LookupError):
        internal_memory.recall(
            1, "astronomy", path=path
        )


def test_shared_notes_owner_only(
    workflow_database, monkeypatch
):
    path, _ = workflow_database
    prepare(monkeypatch)

    create_note(path, "Synthetic private memory")

    with pytest.raises(CapabilityDenied):
        internal_memory.recall(
            2, "private memory", path=path
        )

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "public"
    )

    with pytest.raises(CapabilityDenied):
        internal_memory.recall(
            1, "private memory", path=path
        )


def test_shared_notes_emergency_stop(
    workflow_database, monkeypatch
):
    path, _ = workflow_database
    prepare(monkeypatch)

    create_note(path, "Synthetic private memory")

    enable(monkeypatch, stopped=True)

    with pytest.raises(CapabilityDenied):
        internal_memory.recall(
            1, "private memory", path=path
        )


def test_notes_ranking_candidate_limit():
    assert MAX_CANDIDATES == 830

    candidate = {
        "source": "notes",
        "id": "synthetic",
        "revision": 1,
        "updated_at": 1,
        "title": "Astronomy",
        "content": "Synthetic astronomy note",
    }

    assert select_candidates(
        "astronomy", [candidate]
    )[0]["source"] == "notes"

    with pytest.raises(ValueError):
        select_candidates(
            "astronomy",
            [candidate] * 831,
        )
