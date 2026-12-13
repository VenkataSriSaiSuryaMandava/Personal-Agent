"""Task validation, authorization separation and real IPC."""

import tempfile
import threading
from pathlib import Path

import pytest

from aegis.distributed import tasks_engine as engine
from aegis.distributed import tasks_host as host
from aegis.distributed import tasks_protocol as protocol
from aegis.distributed.tasks_server import Server, Session
from aegis.schemas.workspaces import WorkspaceRecord


def private(monkeypatch):
    monkeypatch.setenv("AEGIS_TASKS_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")


def task(**changes):
    return WorkspaceRecord.model_validate({
        "title": "Synthetic task",
        "status": "todo",
        **changes,
    })


def test_task_lifecycle_preserved():
    result = engine.describe()

    assert result["statuses"] == [
        "todo", "in_progress", "completed",
    ]

    assert result["execution_authorized"] is False


@pytest.mark.parametrize("status", [
    "todo", "in_progress", "completed",
])
def test_existing_task_statuses(status):
    result = engine.prepare(
        "create",
        task(status=status).model_dump(),
    )

    assert result["record"]["status"] == status
    assert result["execution_authorized"] is False


@pytest.mark.parametrize("priority", [
    "low", "normal", "high",
])
def test_existing_priorities(priority):
    result = engine.prepare(
        "create",
        task(priority=priority).model_dump(),
    )

    assert result["record"]["priority"] == priority


def test_task_normalization():
    result = engine.prepare(
        "create",
        task(
            title="  Synthetic task  ",
            scheduled_at="2026-12-13T10:30:00-08:00",
        ).model_dump(),
    )

    assert result["record"]["title"] == "Synthetic task"
    assert result["record"]["scheduled_at"] == (
        "2026-12-13T18:30:00+00:00"
    )


@pytest.mark.parametrize("status", [
    "applied", "running", "approved", "invalid",
])
def test_invalid_status(status):
    with pytest.raises(ValueError):
        engine.prepare(
            "create",
            task(status=status).model_dump(),
        )


@pytest.mark.parametrize("revision", [
    None, True, 0, -1, "1", 9007199254740991,
])
def test_invalid_update_revision(revision):
    with pytest.raises(ValueError):
        engine.prepare(
            "update",
            task().model_dump(),
            revision,
        )


def test_update_preserves_revision():
    result = engine.prepare(
        "update",
        task(status="completed").model_dump(),
        7,
    )

    assert result["expected_revision"] == 7
    assert result["record"]["status"] == "completed"


@pytest.mark.parametrize("operation", [
    "execute", "delete", "schedule",
    "authorize", "send_email",
])
def test_unsupported_operations(operation):
    with pytest.raises(ValueError):
        protocol.process({
            "operation": operation,
            "record": task().model_dump(),
            "expected_revision": None,
        })


def test_rejects_unexpected_private_fields():
    with pytest.raises(ValueError):
        protocol.process({
            "operation": "create",
            "record": task().model_dump(),
            "expected_revision": None,
            "credentials": "synthetic",
        })


def test_guest_cannot_use_private_worker(monkeypatch):
    private(monkeypatch)
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(host.TasksUnavailable):
        host.prepare_task("create", task())


def test_no_fallback_when_worker_unavailable(monkeypatch):
    private(monkeypatch)

    def fail(payload):
        raise OSError("Unavailable")

    monkeypatch.setattr(host, "exchange", fail)

    with pytest.raises(host.TasksUnavailable):
        host.prepare_task("create", task())


def test_tampered_worker_response(monkeypatch):
    private(monkeypatch)

    result = engine.prepare(
        "create",
        task().model_dump(),
    )

    result["execution_authorized"] = True

    monkeypatch.setattr(
        host, "exchange", lambda payload: result,
    )

    with pytest.raises(host.TasksUnavailable):
        host.prepare_task("create", task())


def test_tampered_task_data(monkeypatch):
    private(monkeypatch)

    result = engine.prepare(
        "create",
        task().model_dump(),
    )

    result["record"]["status"] = "completed"

    monkeypatch.setattr(
        host, "exchange", lambda payload: result,
    )

    with pytest.raises(host.TasksUnavailable):
        host.prepare_task("create", task())


def test_local_compatibility(monkeypatch):
    monkeypatch.setenv("AEGIS_TASKS_SERVICE", "0")

    assert host.prepare_task(
        "create", task(),
    ) == task()


def test_real_unix_worker(monkeypatch):
    private(monkeypatch)

    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        address = str(Path(directory) / "tasks.sock")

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

                assert host.lifecycle() == engine.describe()

                result = host.prepare_task(
                    "create",
                    task(title="  Synthetic task  "),
                )

                assert result.title == "Synthetic task"

                result = host.prepare_task(
                    "update",
                    task(status="completed"),
                    1,
                )

                assert result.status == "completed"

            finally:
                server.shutdown()
                thread.join(timeout=5)
