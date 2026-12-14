import pytest

from aegis.services import discovery_capacity as capacity
from aegis.services import discovery_ingestion as ingestion


@pytest.fixture
def owner_runtime(monkeypatch):
    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "private",
    )
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    monkeypatch.setattr(
        capacity, "public_runtime", lambda: False,
    )

    monkeypatch.setattr(
        ingestion,
        "require_discovery_enabled",
        lambda path: None,
    )


def test_private_capacity(owner_runtime):
    assert capacity.source_limit(1) == 2000

    assert capacity.cache_limit(1) == (
        512 * 1024 * 1024
    )


def test_guest_capacity_unchanged(owner_runtime):
    assert capacity.source_limit(2) == 100

    assert capacity.cache_limit(2) == (
        64 * 1024 * 1024
    )


def test_public_owner_capacity_unchanged(
    owner_runtime, monkeypatch,
):
    monkeypatch.setattr(
        capacity, "public_runtime", lambda: True,
    )

    assert capacity.source_limit(1) == 100


def test_guest_ingestion_denied(
    owner_runtime, tmp_path,
):
    with pytest.raises(PermissionError):
        ingestion.ingest_sources(
            2,
            [],
            lambda: None,
            tmp_path / "synthetic.db",
        )


def test_invalid_refresh_limit(
    owner_runtime, tmp_path,
):
    with pytest.raises(ValueError):
        ingestion.ingest_sources(
            1,
            [],
            lambda: None,
            tmp_path / "synthetic.db",
            refresh_limit=6,
        )


def test_incremental_ingestion(
    owner_runtime, monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        ingestion,
        "register_sources",
        lambda *args, **kwargs: {
            "registered": [{"id": "synthetic"}],
            "existing": 1,
            "disabled": 1,
            "import_only": 0,
            "capacity_limited": 0,
        },
    )

    def source(identifier, enabled):
        return {
            "id": identifier,
            "provider": "lever",
            "board": identifier,
            "enabled": enabled,
            "revision": 1,
            "last_success_at": None,
            "last_attempt_at": None,
        }

    monkeypatch.setattr(
        ingestion.discovery,
        "list_sources",
        lambda *args: [
            source("synthetic", True),
            source("disabled", False),
            source("unrelated", True),
        ],
    )

    calls = []

    def refresh(user_id, identifier, path, **kwargs):
        calls.append(identifier)

        kwargs["before_write"]()

        return {
            "result": "success",
            "count": 12,
        }

    monkeypatch.setattr(
        ingestion, "refresh_source", refresh,
    )

    result = ingestion.ingest_sources(
        1,
        [
            "https://jobs.lever.co/synthetic",
            "https://jobs.lever.co/disabled",
        ],
        lambda: None,
        tmp_path / "synthetic.db",
    )

    assert calls == ["synthetic"]

    assert result["new_sources"] == 1
    assert result["sources_attempted"] == 1
    assert result["retrieved_listing_count"] == 12
    assert result["disabled_sources"] == 1


def test_session_revocation_prevents_refresh(
    owner_runtime, monkeypatch, tmp_path,
):
    checks = []

    def authorize():
        checks.append(True)

        if len(checks) > 1:
            raise PermissionError("Session revoked")

    def register(*args, **kwargs):
        kwargs["check_permission"]()

        raise AssertionError(
            "Registration should not continue"
        )

    monkeypatch.setattr(
        ingestion,
        "register_sources",
        register,
    )

    with pytest.raises(PermissionError):
        ingestion.ingest_sources(
            1,
            ["https://jobs.lever.co/synthetic"],
            authorize,
            tmp_path / "synthetic.db",
        )
