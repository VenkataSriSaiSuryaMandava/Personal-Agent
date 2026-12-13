from types import SimpleNamespace

import pytest

from aegis.services.agents import internal_memory
from aegis.services.agents.permissions import CapabilityDenied
from aegis.storage import workspaces
from aegis.schemas.workspaces import WorkspaceRecord

from test_workflow_engine import workflow_database


def enable(monkeypatch, stopped=False):
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "0")

    monkeypatch.setattr(
        internal_memory,
        "load_settings",
        lambda path: SimpleNamespace(
            settings=SimpleNamespace(
                emergency_stop=stopped,
                retain_conversations=True,
            ),
        ),
    )


def record(user_id, path, workspace="memory"):
    return workspaces.create_record(
        user_id,
        workspace,
        WorkspaceRecord(
            title="Synthetic internal record",
            detail="Test",
            notes="Never included in the index",
            status="active" if workspace == "memory" else "todo",
            priority="normal",
            reference="",
            scheduled_at="",
        ),
        path,
    )


def test_automatic_index(workflow_database, monkeypatch):
    path, _ = workflow_database
    enable(monkeypatch)

    memory = record(1, path)
    task = record(1, path, "tasks")

    result = internal_memory.snapshot(1, path)

    assert result["local_only"] is True
    assert result["counts"]["explicit"] == 1
    assert result["counts"]["working"] == 1
    assert result["categories"]["explicit"][0]["id"] == memory["id"]
    assert result["categories"]["working"][0]["id"] == task["id"]
    assert "Never included in the index" not in str(result)


@pytest.mark.parametrize(
    "identity",
    [2, 0, -1, True, "1", None],
)
def test_owner_isolation(
    workflow_database, monkeypatch, identity,
):
    path, _ = workflow_database
    enable(monkeypatch)

    record(1, path)

    with pytest.raises(CapabilityDenied):
        internal_memory.snapshot(identity, path)

    assert internal_memory.snapshot(
        1, path,
    )["counts"]["explicit"] == 1


@pytest.mark.parametrize(
    "variable,value",
    [
        ("AEGIS_RUNTIME_MODE", "public"),
        ("AEGIS_DEMO_MODE", "1"),
        ("AEGIS_PUBLIC_DEMO", "1"),
    ],
)
def test_guest_denial(
    workflow_database, monkeypatch, variable, value,
):
    path, _ = workflow_database
    enable(monkeypatch)
    monkeypatch.setenv(variable, value)

    with pytest.raises(CapabilityDenied):
        internal_memory.snapshot(1, path)


def test_emergency_stop(workflow_database, monkeypatch):
    path, _ = workflow_database
    enable(monkeypatch, stopped=True)

    with pytest.raises(CapabilityDenied):
        internal_memory.snapshot(1, path)


def test_environment_emergency_stop(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)
    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    with pytest.raises(CapabilityDenied):
        internal_memory.snapshot(1, path)


def test_deleted_memory_not_recalled(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    saved = record(1, path)

    assert internal_memory.snapshot(
        1, path
    )["counts"]["explicit"] == 1

    workspaces.delete_record(
        1, "memory", saved["id"], saved["revision"], path,
    )

    assert internal_memory.snapshot(
        1, path
    )["counts"]["explicit"] == 0


def synthetic_recall_record(path, title, notes):
    return workspaces.create_record(
        1,
        "memory",
        WorkspaceRecord(
            title=title,
            detail="Synthetic fixture",
            notes=notes,
            status="active",
            priority="normal",
            reference="",
            scheduled_at="",
        ),
        path,
    )


def mock_context(monkeypatch):
    from aegis.distributed.context_mcp import assemble

    monkeypatch.setattr(
        internal_memory,
        "invoke",
        lambda skill, arguments: assemble(arguments),
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Remote Engineering", {"remote", "engineering"}),
        ("Data-engineering!", {"data", "engineering"}),
        ("Find the remote jobs", {"remote", "jobs"}),
        ("Python, SQL", {"python", "sql"}),
        ("Café", {"café"}),
        ("", set()),
    ],
)
def test_keyword_extraction(value, expected):
    assert internal_memory.keywords(value) == expected


def test_relevant_local_recall(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)
    mock_context(monkeypatch)

    relevant = synthetic_recall_record(
        path,
        "Remote engineering preference",
        "Prefer remote data engineering positions",
    )

    synthetic_recall_record(
        path,
        "Grocery shopping",
        "Buy apples and oranges",
    )

    result = internal_memory.recall(
        1, "remote engineering", path=path,
    )

    assert result["local_only"] is True
    assert len(result["matches"]) == 1
    assert result["matches"][0]["id"] == relevant["id"]
    assert result["input_bytes"] > 0
    assert result["serialized_bytes"] > 0


def test_no_match_returns_empty(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    synthetic_recall_record(
        path, "Gardening", "Water plants",
    )

    result = internal_memory.recall(
        1, "quantum computing", path=path,
    )

    assert result["matches"] == []
    assert result["input_bytes"] == 0


def test_recall_guest_denial(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(CapabilityDenied):
        internal_memory.recall(
            1, "engineering", path=path,
        )


def test_recall_deleted_record(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    record = synthetic_recall_record(
        path, "Engineering", "Remote role",
    )

    workspaces.delete_record(
        1, "memory", record["id"],
        record["revision"], path,
    )

    result = internal_memory.recall(
        1, "engineering", path=path,
    )

    assert result["matches"] == []


def test_recall_deleted_during_context(
    workflow_database, monkeypatch,
):
    from aegis.distributed.context_mcp import assemble

    path, _ = workflow_database
    enable(monkeypatch)

    record = synthetic_recall_record(
        path, "Engineering", "Remote role",
    )

    def invoke_and_delete(skill, arguments):
        workspaces.delete_record(
            1, "memory", record["id"],
            record["revision"], path,
        )
        return assemble(arguments)

    monkeypatch.setattr(
        internal_memory,
        "invoke",
        invoke_and_delete,
    )

    with pytest.raises(LookupError):
        internal_memory.recall(
            1, "engineering", path=path,
        )


def test_recall_context_mismatch(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    synthetic_recall_record(
        path, "Engineering", "Remote role",
    )

    monkeypatch.setattr(
        internal_memory,
        "invoke",
        lambda skill, arguments: {
            "input_bytes": 0,
            "serialized_bytes": 0,
        },
    )

    with pytest.raises(RuntimeError):
        internal_memory.recall(
            1, "engineering", path=path,
        )


@pytest.mark.parametrize("limit", [0, 9, True, "8"])
def test_invalid_recall_limit(
    workflow_database, monkeypatch, limit,
):
    path, _ = workflow_database
    enable(monkeypatch)

    with pytest.raises(ValueError):
        internal_memory.recall(
            1, "engineering", limit, path=path,
        )


def test_recall_emergency_stop(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch, stopped=True)

    with pytest.raises(CapabilityDenied):
        internal_memory.recall(
            1, "engineering", path=path,
        )


def test_recall_context_budget(
    workflow_database, monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)
    mock_context(monkeypatch)

    for index in range(12):
        synthetic_recall_record(
            path,
            f"Engineering record {index}",
            "engineering " * 100,
        )

    result = internal_memory.recall(
        1, "engineering", path=path,
    )

    assert 1 <= len(result["matches"]) <= 8
    assert result["input_bytes"] <= 16000

    assert len(
        internal_memory.encode(result["matches"])
    ) <= 4000
