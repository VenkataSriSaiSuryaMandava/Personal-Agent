import pytest

from aegis.services.agents import agent_memory
from aegis.services.agents.permissions import CapabilityDenied
from aegis.security.gateway import ProviderUnavailable
from aegis.storage.settings import load_settings, save_settings

from test_workflow_engine import workflow_database


def enable(monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "0")


def recalled():
    return {
        "matches": [{
            "id": "synthetic-memory",
            "title": "Synthetic Company",
            "content": "Private synthetic preference",
        }],
        "input_bytes": 120,
        "serialized_bytes": 160,
        "local_only": True,
    }


def test_agent_retrieves_relevant_memory(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    calls = []

    def retrieve(user_id, query, limit, *, path):
        calls.append((user_id, query, limit))
        return recalled()

    monkeypatch.setattr(
        agent_memory, "recall", retrieve,
    )

    result = agent_memory.company_memory_metrics(
        1,
        "Synthetic Company",
        path,
        reauthorize=lambda: None,
    )

    assert calls == [
        (1, "Synthetic Company", 4),
    ]

    assert result == {
        "status": "prepared",
        "matches": 1,
        "input_bytes": 120,
        "serialized_bytes": 160,
        "local_only": True,
    }

    assert "Private synthetic preference" not in str(result)
    assert "synthetic-memory" not in str(result)


def test_guest_does_not_retrieve_memory(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "public",
    )

    def forbidden(*args, **kwargs):
        pytest.fail("Guest memory retrieval attempted")

    monkeypatch.setattr(
        agent_memory, "recall", forbidden,
    )

    assert agent_memory.company_memory_metrics(
        1,
        "Synthetic Company",
        path,
        reauthorize=lambda: None,
    ) is None


def test_invalid_owner_denied(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    with pytest.raises(CapabilityDenied):
        agent_memory.prepare_company_context(
            2,
            "Synthetic Company",
            path,
            reauthorize=lambda: None,
        )


def test_unavailable_worker(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    def unavailable(*args, **kwargs):
        raise ProviderUnavailable("Unavailable")

    monkeypatch.setattr(
        agent_memory, "recall", unavailable,
    )

    result = agent_memory.company_memory_metrics(
        1,
        "Synthetic Company",
        path,
        reauthorize=lambda: None,
    )

    assert result["status"] == "unavailable"
    assert result["matches"] == 0


def test_permission_revision_changes(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    def changed(*args, **kwargs):
        previous = load_settings(path)

        save_settings(
            previous.settings.model_copy(
                update={"emergency_stop": True},
            ),
            previous.revision,
            path,
        )

        return recalled()

    monkeypatch.setattr(
        agent_memory, "recall", changed,
    )

    with pytest.raises(CapabilityDenied):
        agent_memory.prepare_company_context(
            1,
            "Synthetic Company",
            path,
            reauthorize=lambda: None,
        )


def test_session_checked_before_and_after(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    calls = []

    monkeypatch.setattr(
        agent_memory,
        "recall",
        lambda *args, **kwargs: recalled(),
    )

    agent_memory.prepare_company_context(
        1,
        "Synthetic Company",
        path,
        reauthorize=lambda: calls.append("checked"),
    )

    assert calls == ["checked", "checked"]


def test_revoked_session_rejects_result(
    workflow_database,
    monkeypatch,
):
    path, _ = workflow_database
    enable(monkeypatch)

    calls = []

    def check_session():
        calls.append(True)

        if len(calls) > 1:
            raise CapabilityDenied("Session revoked")

    monkeypatch.setattr(
        agent_memory,
        "recall",
        lambda *args, **kwargs: recalled(),
    )

    with pytest.raises(CapabilityDenied):
        agent_memory.prepare_company_context(
            1,
            "Synthetic Company",
            path,
            reauthorize=check_session,
        )
