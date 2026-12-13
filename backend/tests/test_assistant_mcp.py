"""Assistant MCP lifecycle and stream regression."""

import time

import pytest

from aegis.distributed import assistant_mcp as mcp
from aegis.distributed import assistant_host as host
from aegis.distributed import assistant_mcp_host as client
from aegis.distributed.assistant_protocol import encode, MAX_MESSAGE
from aegis.distributed.assistant_stream import Stream
from aegis.distributed.skills import reviewed_tool
from aegis.services.agents.permissions import CapabilityDenied


def message(method, params=None, identifier=1):
    result = {
        "jsonrpc": "2.0",
        "method": method,
        "params": params if params is not None else {},
    }

    if identifier is not None:
        result["id"] = identifier

    return result


def private(monkeypatch):
    monkeypatch.setenv("AEGIS_ASSISTANT_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")


def initialize(session):
    result = session.process(message(
        "initialize",
        {
            "protocolVersion": mcp.VERSION,
            "capabilities": {},
            "clientInfo": {
                "name": "synthetic-client",
                "version": "1",
            },
        },
    ))

    assert result["result"] == mcp.INITIALIZATION

    assert session.process(message(
        "notifications/initialized",
        identifier=None,
    )) is None


class SimulatedSocket:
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


@pytest.mark.parametrize("skill,tool", [
    ("assistant-planning", "assistant.plan"),
    ("assistant-catalog", "assistant.catalog"),
])
def test_packaged_skill_integrity(skill, tool):
    assert reviewed_tool(skill) == tool


def test_discovery_requires_initialization():
    result = mcp.Session().process(
        message("tools/list")
    )

    assert "error" in result


def test_tool_requires_initialization():
    result = mcp.Session().process(message(
        "tools/call",
        {"name": "assistant.catalog", "arguments": {}},
    ))

    assert "error" in result


def test_exact_catalog():
    session = mcp.Session()
    initialize(session)

    result = session.process(message("tools/list"))

    assert result["result"] == {"tools": mcp.TOOLS}


@pytest.mark.parametrize("tool", [
    "terminal.execute",
    "email.send",
    "browser.navigate",
    "assistant.execute",
    "assistant.authorize",
])
def test_unregistered_tool_denied(tool):
    session = mcp.Session()
    initialize(session)

    result = session.process(message(
        "tools/call",
        {"name": tool, "arguments": {}},
    ))

    assert "error" in result


@pytest.mark.parametrize("arguments", [
    {},
    {"workflow_type": "memory_context"},
    {
        "workflow_type": "memory_context",
        "capability": "memory.context",
        "version": True,
    },
    {
        "workflow_type": "memory_context",
        "capability": "memory.context",
        "version": 1,
        "approved": True,
    },
    {
        "workflow_type": "memory_context",
        "capability": "career.refresh_source",
        "version": 1,
    },
])
def test_invalid_plan_arguments(arguments):
    with pytest.raises(ValueError):
        mcp.call_tool("assistant.plan", arguments)


def test_plan_never_grants_permission():
    result = mcp.call_tool(
        "assistant.plan",
        {
            "workflow_type": "memory_context",
            "capability": "memory.context",
            "version": 1,
        },
    )

    assert result["authorization_granted"] is False
    assert result["external_action_granted"] is False
    assert result["automatic_retry_granted"] is False


def test_catalog_rejects_private_arguments():
    with pytest.raises(ValueError):
        mcp.call_tool(
            "assistant.catalog",
            {"private_data": "synthetic"},
        )


def test_unknown_skill_denied(monkeypatch):
    private(monkeypatch)

    with pytest.raises(CapabilityDenied):
        client.invoke("unregistered-skill", {})


def test_no_fallback(monkeypatch):
    private(monkeypatch)

    def unavailable(*args, **kwargs):
        raise CapabilityDenied("Unavailable")

    monkeypatch.setattr(client, "invoke", unavailable)

    with pytest.raises(CapabilityDenied):
        host.prepare_plan(
            "memory_context", "memory.context", 1,
        )


def test_guest_cannot_reach_private_mcp(monkeypatch):
    private(monkeypatch)
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(CapabilityDenied):
        client.invoke("assistant-catalog", {})


@pytest.mark.parametrize("chunk_size", [
    1, 7, 64, 4096,
])
def test_coalesced_and_fragmented_messages(chunk_size):
    messages = [
        message(
            "notifications/initialized",
            identifier=None,
        ),
        message("tools/list", identifier=2),
        message(
            "tools/call",
            {
                "name": "assistant.catalog",
                "arguments": {},
            },
            identifier=3,
        ),
    ]

    wire = b"".join(
        encode(item) + bytes([10])
        for item in messages
    )

    stream = Stream(
        SimulatedSocket(wire, chunk_size)
    )

    assert [
        stream.receive()
        for _ in messages
    ] == messages

    assert not stream.buffer


def test_stream_duplicate_fields_denied():
    stream = Stream(SimulatedSocket(
        b'{"id":1,"id":2}' + bytes([10])
    ))

    with pytest.raises(ValueError, match="Duplicate"):
        stream.receive()


def test_stream_nonfinite_json_denied():
    stream = Stream(SimulatedSocket(
        b'{"value":NaN}' + bytes([10])
    ))

    with pytest.raises(ValueError, match="Non-finite"):
        stream.receive()


def test_stream_oversize_denied():
    stream = Stream(SimulatedSocket(
        b"x" * (MAX_MESSAGE + 1)
    ))

    with pytest.raises(ValueError, match="too large"):
        stream.receive()


def test_stream_incomplete_denied():
    stream = Stream(SimulatedSocket(
        b'{"id":1}'
    ))

    with pytest.raises(ValueError, match="Incomplete"):
        stream.receive()


def test_expired_session_denied():
    stream = Stream(
        SimulatedSocket(b'{}' + bytes([10])),
        deadline=time.monotonic() - 1,
    )

    with pytest.raises(TimeoutError, match="deadline"):
        stream.receive()


def test_shared_deadline_not_reset():
    wire = (
        b'{"id":1}' + bytes([10])
        + b'{"id":2}' + bytes([10])
    )

    stream = Stream(SimulatedSocket(wire))

    deadline = stream.deadline

    assert stream.receive() == {"id": 1}
    assert stream.deadline == deadline

    assert stream.receive() == {"id": 2}
    assert stream.deadline == deadline


def test_session_message_limit():
    stream = Stream(SimulatedSocket(
        (b'{}' + bytes([10])) * 7
    ))

    for _ in range(6):
        assert stream.receive() == {}

    with pytest.raises(ValueError, match="limit"):
        stream.receive()


def test_second_tool_call_denied():
    session = mcp.Session()
    initialize(session)

    payload = message(
        "tools/call",
        {
            "name": "assistant.catalog",
            "arguments": {},
        },
    )

    assert "result" in session.process(payload)
    assert "error" in session.process(payload)


def test_direct_mcp_requires_distributed_mode(monkeypatch):
    monkeypatch.setenv("AEGIS_ASSISTANT_SERVICE", "0")

    with pytest.raises(CapabilityDenied):
        client.invoke("assistant-catalog", {})
