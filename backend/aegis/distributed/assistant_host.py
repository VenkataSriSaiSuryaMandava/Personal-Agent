"""Owner-controlled assistant plan verification."""

import os
import socket

from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer
from aegis.distributed.assistant_engine import plan, catalog
from aegis.distributed.assistant_protocol import (
    ADDRESS,
    DEADLINE,
    encode,
    receive,
    send,
)
from aegis.services.agents.permissions import CapabilityDenied


SLOTS = BoundedSemaphore(2)


def exchange(payload, address=ADDRESS):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(DEADLINE)
        connection.connect(address)

        check_peer(connection)

        send(connection, payload)

        return receive(connection)


def verified(payload, expected):
    if not SLOTS.acquire(blocking=False):
        raise CapabilityDenied("Assistant service busy")

    try:
        result = exchange(payload)

        if encode(result) != encode(expected):
            raise ValueError("Assistant response mismatch")

        return expected

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        UnicodeError,
    ):
        raise CapabilityDenied(
            "Assistant service unavailable"
        ) from None

    finally:
        SLOTS.release()


def distributed_enabled():
    mode = os.getenv("AEGIS_ASSISTANT_SERVICE", "0")

    if mode == "0":
        return False

    if (
        mode != "1"
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
    ):
        raise CapabilityDenied("Assistant unavailable")

    return True


def invoke_skill(skill, arguments):
    from aegis.distributed.assistant_mcp_host import invoke

    if not SLOTS.acquire(blocking=False):
        raise CapabilityDenied("Assistant service busy")

    try:
        return invoke(skill, arguments)

    finally:
        SLOTS.release()


def prepare_plan(workflow_type, capability, version):
    expected = plan(
        workflow_type,
        capability,
        version,
    )

    if not distributed_enabled():
        return expected

    return invoke_skill(
        "assistant-planning",
        {
            "workflow_type": workflow_type,
            "capability": capability,
            "version": version,
        },
    )


def tool_catalog():
    expected = {"tools": catalog()}

    if not distributed_enabled():
        return expected

    return invoke_skill("assistant-catalog", {})


def health():
    if encode(exchange(
        {"operation": "health"},
    )) != encode({"status": "ok", "version": 1}):
        raise RuntimeError("Assistant unhealthy")


if __name__ == "__main__":
    health()
