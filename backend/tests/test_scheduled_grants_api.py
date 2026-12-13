"""Authenticated scheduling and authorization regression."""

import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from aegis.main import app
from aegis.storage.database import connect


BASE = "/api/v1/workflows"


@pytest.fixture
def scheduled_api(authenticated_environment, monkeypatch):
    client, service, token, path, clock = authenticated_environment

    for name, value in {
        "AEGIS_RUNTIME_MODE": "private",
        "AEGIS_PUBLIC_DEMO": "0",
        "AEGIS_DEMO_MODE": "0",
        "AEGIS_EMERGENCY_STOP": "0",
        "AEGIS_BACKGROUND_SCHEDULER": "0",
    }.items():
        monkeypatch.setenv(name, value)

    now = int(time.time())
    clock[0] = now

    with connect(path) as db:
        db.execute("""
            UPDATE auth_sessions
            SET created_at = ?,
                last_seen_at = ?,
                expires_at = ?
        """, (now, now, now + 43200))

    memory = client.post(
        "/api/v1/workspaces/memory",
        json={
            "title": "Synthetic scheduled memory",
            "status": "active",
            "detail": "Synthetic test content",
        },
    )

    assert memory.status_code == 200
    record = memory.json()

    payload = {
        "workflow_type": "memory_context",
        "target_id": record["id"],
        "expected_revision": record["revision"],
        "request_key": str(uuid4()),
        "scheduled_at": now + 600,
    }

    result = client.post(BASE, json=payload)

    assert result.status_code == 200

    return client, result.json(), path, payload


def approval(run):
    return {
        "expected_revision": run["revision"],
        "approve": True,
    }


def test_schedule_authorize_revoke(scheduled_api):
    client, run, _, payload = scheduled_api
    url = BASE + "/" + run["id"]

    detail = client.get(url).json()

    assert detail["schedule_authorization"] is None
    assert detail["steps"][0]["available_at"] == payload["scheduled_at"]

    approved = client.post(
        url + "/schedule/authorize",
        json=approval(run),
    )

    assert approved.status_code == 200
    assert approved.json()["status"] == "authorized"
    assert approved.headers["cache-control"] == "no-store"

    grant = client.get(url).json()["schedule_authorization"]

    assert grant["status"] == "authorized"
    assert set(grant) == {
        "status", "scheduled_at", "expires_at",
    }

    assert client.post(
        url + "/schedule/revoke",
    ).status_code == 200

    grant = client.get(url).json()["schedule_authorization"]

    assert grant["status"] == "revoked"


@pytest.mark.parametrize("value", [
    False, 1, "true", None,
])
def test_explicit_approval_required(scheduled_api, value):
    client, run, _, _ = scheduled_api

    result = client.post(
        BASE + "/" + run["id"] + "/schedule/authorize",
        json={
            "expected_revision": run["revision"],
            "approve": value,
        },
    )

    assert result.status_code == 422


def test_future_workflow_cannot_execute(scheduled_api):
    client, run, _, _ = scheduled_api

    result = client.post(
        BASE + "/" + run["id"] + "/execute",
    )

    assert result.status_code == 200
    assert result.json()["status"] == "queued"
    assert result.json()["steps"][0]["attempt_count"] == 0


def test_foreign_origin_denied(scheduled_api):
    client, run, _, _ = scheduled_api

    result = client.post(
        BASE + "/" + run["id"] + "/schedule/authorize",
        headers={"Origin": "https://example.invalid"},
        json=approval(run),
    )

    assert result.status_code == 403


def test_grant_requires_live_session(scheduled_api):
    owner, run, _, _ = scheduled_api

    with TestClient(app) as client:
        result = client.post(
            BASE + "/" + run["id"] + "/schedule/authorize",
            headers={
                "x-aegis-gateway-token":
                    owner.headers["x-aegis-gateway-token"],
            },
            json=approval(run),
        )

    assert result.status_code == 401


def test_grant_requires_gateway(scheduled_api):
    _, run, _, _ = scheduled_api

    with TestClient(app) as client:
        result = client.post(
            BASE + "/" + run["id"] + "/schedule/authorize",
            json=approval(run),
        )

    assert result.status_code == 403


def test_duplicate_authorization_conflict(scheduled_api):
    client, run, _, _ = scheduled_api
    url = BASE + "/" + run["id"] + "/schedule/authorize"

    assert client.post(
        url, json=approval(run),
    ).status_code == 200

    assert client.post(
        url, json=approval(run),
    ).status_code == 409


def test_schedule_request_idempotency(scheduled_api):
    client, run, _, payload = scheduled_api

    result = client.post(BASE, json=payload)

    assert result.status_code == 200
    assert result.json()["id"] == run["id"]

    changed = {
        **payload,
        "scheduled_at": payload["scheduled_at"] + 600,
    }

    assert client.post(
        BASE, json=changed,
    ).status_code == 409


def test_revocation_rejects_body(scheduled_api):
    client, run, _, _ = scheduled_api

    result = client.post(
        BASE + "/" + run["id"] + "/schedule/revoke",
        json={"approved": True},
    )

    assert result.status_code == 422


def test_grant_denied_during_emergency_stop(
    scheduled_api, monkeypatch,
):
    client, run, _, _ = scheduled_api

    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    result = client.post(
        BASE + "/" + run["id"] + "/schedule/authorize",
        json=approval(run),
    )

    assert result.status_code == 403
