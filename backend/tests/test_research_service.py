import tempfile
import threading

from pathlib import Path

import pytest

from aegis.distributed import research_host
from aegis.distributed import research_protocol
from aegis.distributed import research_engine

from aegis.distributed.research_server import Server, Session


@pytest.fixture
def inputs():
    return {
        "source": {
            "id": "00000000-0000-4000-8000-000000000001",
            "company": "Synthetic Company",
            "provider": "greenhouse",
            "board": "synthetic",
            "last_success_at": 1000,
            "last_attempt_at": 1000,
            "last_result": "success",
        },
        "count": 3,
        "modes": [
            {"work_mode": "remote", "count": 2},
            {"work_mode": "onsite", "count": 1},
        ],
        "departments": [
            {"department": "Engineering", "count": 2},
            {"department": "Operations", "count": 1},
        ],
        "now": 1100,
    }


def test_company_summary(inputs):
    result = research_engine.summarize(**inputs)

    assert result["open_listings"] == 3

    assert result["workplace_distribution"] == {
        "remote": 2,
        "hybrid": 0,
        "onsite": 1,
        "unknown": 0,
    }

    assert result["identity_verified"] is False

    assert result["provenance"] == (
        "configured_public_job_board"
    )

    assert result["other_department_listings"] == 0
    assert result["stale"] is False


def test_stale_source(inputs):
    inputs["now"] = 100000

    assert research_engine.summarize(
        **inputs
    )["stale"] is True


def test_unknown_refresh_time(inputs):
    inputs["source"]["last_success_at"] = None

    assert research_engine.summarize(
        **inputs
    )["stale"] is True


def test_empty_source(inputs):
    inputs["count"] = 0
    inputs["modes"] = []
    inputs["departments"] = []

    result = research_engine.summarize(**inputs)

    assert result["open_listings"] == 0


def test_top_ten_departments(inputs):
    inputs["count"] = 12

    inputs["modes"] = [
        {"work_mode": "unknown", "count": 12},
    ]

    inputs["departments"] = [
        {"department": f"Team {index:02d}", "count": 1}
        for index in range(10)
    ]

    result = research_engine.summarize(**inputs)

    assert result["other_department_listings"] == 2


@pytest.mark.parametrize("change", [
    "private_field",
    "unknown_provider",
    "invalid_count",
    "mode_mismatch",
    "duplicate_mode",
    "unknown_mode",
    "department_mismatch",
    "duplicate_department",
    "unordered_departments",
    "invalid_timestamp",
])
def test_invalid_summary(inputs, change):
    if change == "private_field":
        inputs["source"]["email"] = "private@example.invalid"

    elif change == "unknown_provider":
        inputs["source"]["provider"] = "manual"

    elif change == "invalid_count":
        inputs["count"] = True

    elif change == "mode_mismatch":
        inputs["modes"][0]["count"] = 1

    elif change == "duplicate_mode":
        inputs["modes"][1]["work_mode"] = "remote"

    elif change == "unknown_mode":
        inputs["modes"][0]["work_mode"] = "invalid"

    elif change == "department_mismatch":
        inputs["departments"][0]["count"] = 1

    elif change == "duplicate_department":
        inputs["departments"][1]["department"] = "Engineering"

    elif change == "unordered_departments":
        inputs["departments"].reverse()

    elif change == "invalid_timestamp":
        inputs["now"] = -1

    with pytest.raises(ValueError):
        research_engine.summarize(**inputs)


def enable_private(monkeypatch):
    monkeypatch.setenv("AEGIS_RESEARCH_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")


def test_verified_worker(inputs, monkeypatch):
    enable_private(monkeypatch)

    monkeypatch.setattr(
        research_host,
        "exchange",
        research_protocol.process,
    )

    assert research_host.company_summary(
        **inputs
    ) == research_engine.summarize(**inputs)


def test_worker_tampering_denied(inputs, monkeypatch):
    enable_private(monkeypatch)

    def tamper(payload):
        result = research_protocol.process(payload)
        result["result"]["identity_verified"] = True
        return result

    monkeypatch.setattr(
        research_host, "exchange", tamper,
    )

    with pytest.raises(research_host.ResearchUnavailable):
        research_host.company_summary(**inputs)


def test_worker_outage_no_fallback(inputs, monkeypatch):
    enable_private(monkeypatch)

    def unavailable(payload):
        raise OSError("Synthetic outage")

    monkeypatch.setattr(
        research_host, "exchange", unavailable,
    )

    with pytest.raises(research_host.ResearchUnavailable):
        research_host.company_summary(**inputs)


def test_public_runtime_denied(monkeypatch):
    enable_private(monkeypatch)

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "public",
    )

    with pytest.raises(research_host.ResearchUnavailable):
        research_host.distributed_enabled()


def test_no_external_authority():
    result = research_protocol.process({
        "operation": "describe",
    })

    assert result["independent_research"] is False
    assert result["external_execution_authorized"] is False


def test_network_research_not_registered():
    with pytest.raises(ValueError):
        research_protocol.process({
            "operation": "browse_web",
        })


def test_real_socket_transport(inputs, monkeypatch):
    enable_private(monkeypatch)

    monkeypatch.setattr(
        "aegis.distributed.research_server.check_peer",
        lambda connection: None,
    )

    monkeypatch.setattr(
        research_host,
        "check_peer",
        lambda connection: None,
    )

    with tempfile.TemporaryDirectory(
        prefix="aegis-research-", dir="/tmp",
    ) as directory:
        address = str(Path(directory) / "r.sock")

        with Server(address, Session) as server:
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )

            thread.start()

            try:
                payload = {
                    "operation": "company_summary",
                    "version": 1,
                    **inputs,
                }

                assert research_host.exchange(
                    payload, address,
                ) == research_protocol.process(payload)

            finally:
                server.shutdown()
                thread.join(timeout=3)
