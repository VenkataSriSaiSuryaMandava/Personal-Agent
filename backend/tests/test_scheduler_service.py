"""Deterministic scheduling and real IPC regression."""

import tempfile
import threading

from pathlib import Path
from uuid import UUID

import pytest

from aegis.distributed import scheduler_engine as engine
from aegis.distributed import scheduler_host as host
from aegis.distributed import scheduler_protocol as protocol
from aegis.distributed.scheduler_server import Server, Session


NOW = 1800000000


def candidate(identifier=1, **changes):
    return {
        "id": str(UUID(int=identifier)),
        "workflow_type": "memory_context",
        "status": "queued",
        "available_at": NOW,
        "revision": 1,
        "attempt_count": 0,
        "cancellation_requested": False,
        **changes,
    }


def private(monkeypatch):
    monkeypatch.setenv("AEGIS_SCHEDULER_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")


def test_due_selection():
    result = engine.select_due(
        [candidate()],
        NOW,
    )

    assert len(result["selected"]) == 1
    assert result["execution_authorized"] is False


def test_future_workflow_excluded():
    result = engine.select_due(
        [candidate(available_at=NOW + 1)],
        NOW,
    )

    assert result["selected"] == []


@pytest.mark.parametrize("status", [
    "running",
    "completed",
    "failed",
    "cancelled",
    "uncertain",
    "waiting_approval",
    "executing",
])
def test_ineligible_status_excluded(status):
    result = engine.select_due(
        [candidate(status=status)],
        NOW,
    )

    assert result["selected"] == []


def test_cancelled_request_excluded():
    result = engine.select_due(
        [candidate(cancellation_requested=True)],
        NOW,
    )

    assert result["selected"] == []


def test_exhausted_attempts_excluded():
    result = engine.select_due(
        [candidate(attempt_count=3)],
        NOW,
    )

    assert result["selected"] == []


def test_deterministic_ordering():
    result = engine.select_due([
        candidate(3),
        candidate(2),
        candidate(1, available_at=NOW - 1),
    ], NOW, 2)

    assert [
        item["id"]
        for item in result["selected"]
    ] == [
        str(UUID(int=1)),
        str(UUID(int=2)),
    ]


@pytest.mark.parametrize("limit", [
    0, 11, True, "10",
])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        engine.select_due([], NOW, limit)


@pytest.mark.parametrize("changes", [
    {"id": "invalid"},
    {"revision": True},
    {"revision": 0},
    {"attempt_count": -1},
    {"attempt_count": 4},
    {"available_at": True},
    {"available_at": -1},
    {"workflow_type": "email_send"},
    {"cancellation_requested": 1},
    {"status": "approved"},
    {"credentials": "synthetic"},
])
def test_invalid_candidate(changes):
    with pytest.raises(ValueError):
        engine.select_due(
            [candidate(**changes)],
            NOW,
        )


def test_duplicate_identifier_denied():
    with pytest.raises(ValueError):
        engine.select_due(
            [candidate(), candidate()],
            NOW,
        )


def test_candidate_capacity():
    with pytest.raises(ValueError):
        engine.select_due(
            [candidate(i) for i in range(101)],
            NOW,
        )


@pytest.mark.parametrize("operation", [
    "execute",
    "authorize",
    "claim",
    "send_email",
    "retry",
])
def test_unregistered_operation_denied(operation):
    with pytest.raises(ValueError):
        protocol.process({
            "operation": operation,
        })


def test_guest_private_worker_denied(monkeypatch):
    private(monkeypatch)

    monkeypatch.setenv(
        "AEGIS_RUNTIME_MODE", "public",
    )

    with pytest.raises(host.SchedulerUnavailable):
        host.due_workflows(
            [candidate()],
            NOW,
        )


def test_worker_unavailable_no_fallback(monkeypatch):
    private(monkeypatch)

    def fail(payload):
        raise OSError("Unavailable")

    monkeypatch.setattr(host, "exchange", fail)

    with pytest.raises(host.SchedulerUnavailable):
        host.due_workflows(
            [candidate()],
            NOW,
        )


def test_tampered_result_denied(monkeypatch):
    private(monkeypatch)

    result = engine.select_due(
        [candidate()],
        NOW,
    )

    result["execution_authorized"] = True

    monkeypatch.setattr(
        host,
        "exchange",
        lambda payload: result,
    )

    with pytest.raises(host.SchedulerUnavailable):
        host.due_workflows(
            [candidate()],
            NOW,
        )


def test_local_compatibility(monkeypatch):
    monkeypatch.setenv(
        "AEGIS_SCHEDULER_SERVICE", "0",
    )

    assert host.due_workflows(
        [candidate()],
        NOW,
    ) == engine.select_due(
        [candidate()],
        NOW,
    )


def test_real_unix_worker(monkeypatch):
    private(monkeypatch)

    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        address = str(
            Path(directory) / "scheduler.sock"
        )

        with Server(address, Session) as server:
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )

            thread.start()

            original = host.exchange

            monkeypatch.setattr(
                host,
                "exchange",
                lambda payload: original(
                    payload, address,
                ),
            )

            try:
                host.health()

                records = [
                    candidate(1),
                    candidate(
                        2,
                        available_at=NOW + 1,
                    ),
                ]

                assert host.due_workflows(
                    records,
                    NOW,
                ) == engine.select_due(
                    records,
                    NOW,
                )

            finally:
                server.shutdown()
                thread.join(timeout=5)
