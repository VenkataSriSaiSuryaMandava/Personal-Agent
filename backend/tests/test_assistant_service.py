"""Assistant planning and transport regression."""

import threading
import tempfile
from pathlib import Path

import pytest

from aegis.distributed import assistant_engine as engine
from aegis.distributed import assistant_host as host
from aegis.distributed import assistant_protocol as protocol
from aegis.distributed.assistant_server import Server, Session
from aegis.services.agents.permissions import CapabilityDenied
from aegis.storage.workflows import WORKFLOW_CAPABILITIES


class SimulatedSocket:
    """Deterministic receive-side framing fixture."""

    def __init__(self, data, chunk_size=4096):
        self.data = bytearray(data)
        self.chunk_size = chunk_size

    def settimeout(self, timeout):
        assert timeout > 0

    def recv(self, size):
        size = min(size, self.chunk_size)

        chunk = bytes(self.data[:size])

        del self.data[:size]

        return chunk


def private(monkeypatch):
    monkeypatch.setenv("AEGIS_ASSISTANT_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")


def test_registry_mapping_matches_existing_workflows():
    assert dict(engine.WORKFLOW_TOOLS) == WORKFLOW_CAPABILITIES


@pytest.mark.parametrize(
    "workflow,capability",
    list(WORKFLOW_CAPABILITIES.items()),
)
def test_registered_workflow_plan(workflow, capability):
    result = engine.plan(workflow, capability, 1)

    assert result["steps"][0]["tool"]["name"] == capability
    assert result["steps"][0]["executor"] == "owner_backend"

    assert result["authorization_granted"] is False
    assert result["external_action_granted"] is False
    assert result["automatic_retry_granted"] is False


@pytest.mark.parametrize("version", [0, 2, True, "1", None])
def test_invalid_version(version):
    with pytest.raises(ValueError):
        engine.plan("memory_context", "memory.context", version)


def test_wrong_capability():
    with pytest.raises(ValueError):
        engine.plan("memory_context", "career.refresh_source", 1)


def test_unknown_workflow():
    with pytest.raises(ValueError):
        engine.plan("external_action", "memory.context", 1)


def test_catalog_contains_registered_tools_only():
    result = engine.catalog()

    assert len(result) == len(engine.CAPABILITIES)

    for tool in result:
        assert tool["authority"] == "owner_backend"


@pytest.mark.parametrize("payload", [
    {"operation": "execute"},
    {"operation": "terminal"},
    {"operation": "send_email"},
    {"operation": "plan", "prompt": "arbitrary"},
    {"operation": "catalog", "credentials": "synthetic"},
    {"operation": "health", "approved": True},
    [],
])
def test_unregistered_operations_denied(payload):
    with pytest.raises(ValueError):
        protocol.process(payload)


def test_duplicate_fields_denied():
    connection = SimulatedSocket(
        b'{"operation":"health","operation":"plan"}'
        + bytes([10])
    )

    with pytest.raises(ValueError, match="Duplicate field"):
        protocol.receive(connection)


def test_multiple_messages_denied():
    connection = SimulatedSocket(
        b'{}' + bytes([10]) + b'{}' + bytes([10])
    )

    with pytest.raises(ValueError, match="Invalid framing"):
        protocol.receive(connection)


def test_oversize_message_denied():
    connection = SimulatedSocket(
        b"x" * (protocol.MAX_MESSAGE + 1)
    )

    with pytest.raises(ValueError, match="Message too large"):
        protocol.receive(connection)


def test_incomplete_message_denied():
    connection = SimulatedSocket(
        b'{"operation":"health"}'
    )

    with pytest.raises(ValueError, match="Incomplete message"):
        protocol.receive(connection)


@pytest.mark.parametrize("chunk_size", [1, 7, 64, 4096])
def test_fragmented_valid_message(chunk_size):
    connection = SimulatedSocket(
        protocol.encode({"operation": "health"})
        + bytes([10]),
        chunk_size=chunk_size,
    )

    assert protocol.receive(connection) == {
        "operation": "health",
    }


def test_absolute_receive_deadline(monkeypatch):
    ticks = iter([
        0.0,
        0.1,
        protocol.DEADLINE + 0.1,
    ])

    monkeypatch.setattr(
        protocol.time,
        "monotonic",
        lambda: next(ticks),
    )

    connection = SimulatedSocket(
        b'{"operation":"health"}' + bytes([10]),
        chunk_size=1,
    )

    with pytest.raises(TimeoutError, match="deadline"):
        protocol.receive(connection)


def test_guest_cannot_use_distributed_assistant(monkeypatch):
    private(monkeypatch)
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(CapabilityDenied):
        host.prepare_plan(
            "memory_context", "memory.context", 1,
        )


def test_tampered_response_denied(monkeypatch):
    private(monkeypatch)

    result = engine.plan(
        "memory_context", "memory.context", 1,
    )

    result["authorization_granted"] = True

    monkeypatch.setattr(
        host, "exchange", lambda payload: result,
    )

    with pytest.raises(CapabilityDenied):
        host.verified(
            {
                "operation": "plan",
                "workflow_type": "memory_context",
                "capability": "memory.context",
                "version": 1,
            },
            engine.plan(
                "memory_context", "memory.context", 1,
            ),
        )


def test_unavailable_worker_no_fallback(monkeypatch):
    private(monkeypatch)

    def fail(payload):
        raise OSError("Unavailable")

    monkeypatch.setattr(host, "exchange", fail)

    with pytest.raises(CapabilityDenied):
        host.verified(
            {"operation": "catalog"},
            {"tools": engine.catalog()},
        )


def test_local_compatibility(monkeypatch):
    monkeypatch.setenv("AEGIS_ASSISTANT_SERVICE", "0")

    assert host.prepare_plan(
        "memory_context", "memory.context", 1,
    ) == engine.plan(
        "memory_context", "memory.context", 1,
    )


def test_real_unix_worker(monkeypatch):
    private(monkeypatch)

    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        address = str(Path(directory) / "assistant.sock")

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
                lambda payload: original(payload, address),
            )

            from aegis.distributed import assistant_mcp_host

            original_invoke = assistant_mcp_host.invoke

            monkeypatch.setattr(
                assistant_mcp_host,
                "invoke",
                lambda skill, arguments: original_invoke(
                    skill, arguments, address,
                ),
            )

            try:
                host.health()

                result = host.prepare_plan(
                    "memory_context", "memory.context", 1,
                )

                assert result == engine.plan(
                    "memory_context", "memory.context", 1,
                )

                assert host.tool_catalog() == {
                    "tools": engine.catalog(),
                }

            finally:
                server.shutdown()
                thread.join(timeout=5)
