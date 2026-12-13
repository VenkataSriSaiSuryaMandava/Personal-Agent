"""Internal memory API and privacy regression coverage."""

import pytest

from fastapi.testclient import TestClient

from aegis.main import app
from aegis.storage.conversations import save_turn
from aegis.storage.settings import (
    load_settings,
    save_settings,
)
from aegis.services.agents import internal_memory
from aegis.distributed.context_mcp import assemble

BASE = "/api/v1/workspaces/memory"


def enable_private(monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "0")
    monkeypatch.setenv("AEGIS_CONTEXT_SERVICE", "0")


def retention(path, enabled):
    previous = load_settings(path)

    return save_settings(
        previous.settings.model_copy(
            update={"retain_conversations": enabled},
        ),
        previous.revision,
        path,
    )


def synthetic_memory(client):
    response = client.post(
        BASE,
        json={
            "title": "Synthetic engineering preference",
            "detail": "Testing",
            "notes": "Remote engineering positions",
            "status": "active",
            "priority": "normal",
            "reference": "",
            "scheduled_at": "",
        },
    )

    assert response.status_code == 200

    return response.json()


@pytest.mark.parametrize(
    "method,suffix",
    [
        ("GET", "/internal"),
        ("POST", "/recall"),
    ],
)
def test_memory_gateway_required(method, suffix):
    with TestClient(app) as client:
        response = client.request(
            method,
            BASE + suffix,
        )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "method,suffix",
    [
        ("GET", "/internal"),
        ("POST", "/recall"),
    ],
)
def test_memory_session_required(
    authenticated_environment,
    method,
    suffix,
):
    owner, _, _, _, _ = authenticated_environment

    with TestClient(app) as client:
        response = client.request(
            method,
            BASE + suffix,
            headers={
                "x-aegis-gateway-token":
                    owner.headers["x-aegis-gateway-token"],
            },
        )

    assert response.status_code == 401


def test_authenticated_memory_index(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    synthetic_memory(client)

    response = client.get(BASE + "/internal")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"

    data = response.json()

    assert data["local_only"] is True
    assert data["counts"]["explicit"] == 1

    assert "Remote engineering positions" not in response.text


def test_authenticated_memory_recall(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    record = synthetic_memory(client)

    response = client.post(
        BASE + "/recall",
        json={"query": "engineering", "limit": 4},
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"

    data = response.json()

    assert data["local_only"] is True
    assert data["matches"][0]["id"] == record["id"]
    assert data["input_bytes"] > 0


@pytest.mark.parametrize(
    "payload",
    [
        {"query": ""},
        {"query": " "},
        {"query": "x" * 501},
        {"query": "engineering", "limit": 0},
        {"query": "engineering", "limit": 9},
        {"query": "engineering", "limit": True},
        {"query": "engineering", "user_id": 2},
        {"query": "engineering", "path": "/private"},
        {"query": "engineering", "destination": "external"},
    ],
)
def test_recall_invalid_payload(
    authenticated_environment,
    monkeypatch,
    payload,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    response = client.post(
        BASE + "/recall",
        json=payload,
    )

    assert response.status_code == 422


def test_memory_query_rejected(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    assert client.get(
        BASE + "/internal?user_id=2",
    ).status_code == 422

    assert client.post(
        BASE + "/recall?external=true",
        json={"query": "engineering"},
    ).status_code == 422


def test_memory_foreign_origin_rejected(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    response = client.post(
        BASE + "/recall",
        json={"query": "engineering"},
        headers={"Origin": "https://example.invalid"},
    )

    assert response.status_code == 403


def test_memory_expired_session(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, now = authenticated_environment

    now[0] += 86400

    assert client.get(
        BASE + "/internal",
    ).status_code == 401


def test_memory_emergency_stop(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    assert client.get(
        BASE + "/internal",
    ).status_code == 403

    assert client.post(
        BASE + "/recall",
        json={"query": "engineering"},
    ).status_code == 403


def test_conversation_retention_controls(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, path, _ = authenticated_environment

    retention(path, True)

    save_turn(
        1,
        "I prefer synthetic astronomy projects",
        "Assistant-generated unsupported statement",
        path=path,
    )

    indexed = client.get(BASE + "/internal")

    assert indexed.status_code == 200

    assert any(
        item["source"] == "conversation"
        for item in indexed.json()["categories"]["episodic"]
    )

    recalled = client.post(
        BASE + "/recall",
        json={"query": "astronomy"},
    )

    assert recalled.status_code == 200

    matches = recalled.json()["matches"]

    assert len(matches) == 1
    assert matches[0]["source"] == "conversation"
    assert "synthetic astronomy" in matches[0]["content"]

    assert (
        "Assistant-generated unsupported statement"
        not in matches[0]["content"]
    )

    retention(path, False)

    indexed = client.get(BASE + "/internal")

    assert indexed.status_code == 200

    assert not any(
        item["source"] == "conversation"
        for item in indexed.json()["categories"]["episodic"]
    )

    recalled = client.post(
        BASE + "/recall",
        json={"query": "astronomy"},
    )

    assert recalled.status_code == 200
    assert recalled.json()["matches"] == []


def test_retention_revoked_during_processing(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, path, _ = authenticated_environment

    retention(path, True)

    save_turn(
        1,
        "Synthetic astronomy preference",
        "Acknowledged",
        path=path,
    )

    def revoke_retention(skill, arguments):
        retention(path, False)
        return assemble(arguments)

    monkeypatch.setattr(
        internal_memory,
        "invoke",
        revoke_retention,
    )

    response = client.post(
        BASE + "/recall",
        json={"query": "astronomy"},
    )

    assert response.status_code == 403
    assert "Synthetic astronomy preference" not in response.text


def test_recall_rejects_context_tampering(
    authenticated_environment,
    monkeypatch,
):
    enable_private(monkeypatch)

    client, _, _, _, _ = authenticated_environment

    synthetic_memory(client)

    monkeypatch.setattr(
        internal_memory,
        "invoke",
        lambda *_: {
            "input_bytes": 0,
            "serialized_bytes": 0,
        },
    )

    response = client.post(
        BASE + "/recall",
        json={"query": "engineering"},
    )

    assert response.status_code == 503
    assert "Remote engineering positions" not in response.text
