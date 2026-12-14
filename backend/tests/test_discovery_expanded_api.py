import pytest

from fastapi.testclient import TestClient

from aegis.main import app
from aegis.services import discovery_capacity
from aegis.services import resume_search_plan
from aegis.services import grounded_discovery_pipeline
from aegis.services import source_discovery_service
from aegis.services import resume_discovery
from aegis.services import discovery_ingestion


ENDPOINT = "/api/v1/career/discovery/execute"
PLAN = "/api/v1/career/discovery/plan"


@pytest.fixture
def owner(
    authenticated_environment,
    monkeypatch,
):
    client, _, _, path, _ = (
        authenticated_environment
    )

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "private",
    )

    monkeypatch.setenv(
        "AEGIS_DEMO_MODE", "0",
    )

    monkeypatch.setenv(
        "AEGIS_PUBLIC_DEMO", "0",
    )

    monkeypatch.setattr(
        discovery_capacity,
        "public_runtime",
        lambda: False,
    )

    return client, path


def test_authentication_required():
    client = TestClient(app)

    assert client.get(
        PLAN
    ).status_code in {401, 403}

    assert client.post(
        ENDPOINT,
        json={"action": "indexed_match"},
    ).status_code in {401, 403}


def test_search_plan(owner, monkeypatch):
    client, _ = owner

    def prepare(user_id, path, *, check_session):
        assert user_id == 1

        check_session()

        return {
            "status": "ready",
            "queries": [{
                "query": "Synthetic reviewed query",
            }],
            "query_count": 1,
            "network_requests": 0,
        }

    monkeypatch.setattr(
        resume_search_plan,
        "prepare_search_plan",
        prepare,
    )

    monkeypatch.delenv(
        "AEGIS_GROUNDED_SEARCH",
        raising=False,
    )

    response = client.get(PLAN)

    assert response.status_code == 200

    result = response.json()

    assert result["query_count"] == 1
    assert result["grounded_search_enabled"] is False
    assert result["approval_required"] is True


@pytest.mark.parametrize("action", [
    "grounded_search",
    "source_ingestion",
    "archive_discovery",
])
def test_external_operation_requires_approval(
    owner, action,
):
    client, _ = owner

    response = client.post(
        ENDPOINT,
        json={
            "action": action,
            "approved": False,
        },
    )

    assert response.status_code == 403


def test_grounded_pipeline_route(
    owner, monkeypatch,
):
    client, _ = owner

    def discover(
        user_id, query, path, *,
        approved, check_session, import_limit,
    ):
        assert user_id == 1
        assert approved is True
        assert import_limit == 3

        check_session()

        return {
            "status": "complete",
            "unique_job_count": 2,
            "provider_requests": 1,
            "private_resume_transmitted": False,
        }

    monkeypatch.setattr(
        grounded_discovery_pipeline,
        "discover_jobs",
        discover,
    )

    response = client.post(
        ENDPOINT,
        json={
            "action": "grounded_search",
            "approved": True,
            "query": "Synthetic reviewed query",
            "import_limit": 3,
        },
    )

    assert response.status_code == 200

    assert response.json()[
        "unique_job_count"
    ] == 2


def test_source_preview_route(
    owner, monkeypatch,
):
    client, _ = owner

    def preview(
        user_id, urls, check_session,
        path, *, include_seed,
    ):
        check_session()

        assert include_seed is True

        return {
            "new_count": 1,
            "network_requests": 0,
        }

    monkeypatch.setattr(
        source_discovery_service,
        "preview_sources",
        preview,
    )

    response = client.post(
        ENDPOINT,
        json={
            "action": "source_preview",
            "include_seed": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["new_count"] == 1


def test_source_ingestion_route(
    owner, monkeypatch,
):
    client, _ = owner

    def ingest(
        user_id, urls, check_session,
        path, *, include_seed,
    ):
        check_session()

        assert user_id == 1

        return {
            "status": "complete",
            "new_sources": 1,
        }

    monkeypatch.setattr(
        discovery_ingestion,
        "ingest_sources",
        ingest,
    )

    response = client.post(
        ENDPOINT,
        json={
            "action": "source_ingestion",
            "approved": True,
            "urls": [
                "https://jobs.lever.co/synthetic",
            ],
        },
    )

    assert response.status_code == 200
    assert response.json()["new_sources"] == 1


def test_indexed_match_does_not_refresh(
    owner, monkeypatch,
):
    client, _ = owner

    def discover(
        user_id, check_session, *,
        path, refresh, offset,
    ):
        check_session()

        assert refresh is False
        assert offset == 100

        return {
            "status": "complete",
            "evaluated": 50,
            "jobs": [],
            "next_offset": None,
        }

    monkeypatch.setattr(
        resume_discovery,
        "discover_from_resume",
        discover,
    )

    response = client.post(
        ENDPOINT,
        json={
            "action": "indexed_match",
            "offset": 100,
        },
    )

    assert response.status_code == 200
    assert response.json()["evaluated"] == 50


def test_public_runtime_denied(
    owner, monkeypatch,
):
    client, _ = owner

    monkeypatch.setattr(
        discovery_capacity,
        "public_runtime",
        lambda: True,
    )

    assert client.get(PLAN).status_code == 403

    assert client.post(
        ENDPOINT,
        json={"action": "indexed_match"},
    ).status_code == 403


@pytest.mark.parametrize("payload", [
    {
        "action": "indexed_match",
        "query": "Unexpected query",
    },
    {
        "action": "source_preview",
        "offset": 10,
    },
    {
        "action": "grounded_search",
        "approved": True,
        "import_limit": 100,
    },
    {
        "action": "indexed_match",
        "offset": True,
    },
    {
        "action": "unknown",
    },
])
def test_invalid_operation_rejected(
    owner, payload,
):
    client, _ = owner

    assert client.post(
        ENDPOINT,
        json=payload,
    ).status_code == 422


def test_indexed_match_worker_unavailable_returns_service_error(owner, monkeypatch):
    from aegis.distributed.career_host import CareerUnavailable

    def unavailable(*args, **kwargs):
        raise CareerUnavailable("synthetic worker unavailable")

    monkeypatch.setattr(resume_discovery, "discover_from_resume", unavailable)
    client, _ = owner
    response = client.post(ENDPOINT, json={"action": "indexed_match"})

    assert response.status_code == 503
    assert response.json() == {"detail": "Career matching temporarily unavailable"}
