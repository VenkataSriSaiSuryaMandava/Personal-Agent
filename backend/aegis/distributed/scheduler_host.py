"""Verified Owner-side scheduling client."""

import os
import socket
import time

from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer
from aegis.distributed.assistant_protocol import encode
from aegis.distributed.scheduler_engine import select_due
from aegis.distributed.scheduler_protocol import ADDRESS
from aegis.distributed.scheduler_stream import (
    Stream,
    SESSION_DEADLINE,
)


SLOTS = BoundedSemaphore(2)


class SchedulerUnavailable(RuntimeError):
    pass


def distributed_enabled():
    mode = os.getenv("AEGIS_SCHEDULER_SERVICE", "0")

    if mode == "0":
        return False

    if (
        mode != "1"
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
    ):
        raise SchedulerUnavailable("Scheduler unavailable")

    return True


def exchange(payload, address=ADDRESS):
    deadline = time.monotonic() + SESSION_DEADLINE

    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(SESSION_DEADLINE)
        connection.connect(address)
        check_peer(connection)

        stream = Stream(
            connection,
            deadline=deadline,
        )

        stream.send(payload)

        result = stream.receive()

        if stream.buffer:
            raise ValueError("Unexpected trailing data")

        stream.remaining()

        return result


def due_workflows(candidates, now, limit=10):
    expected = select_due(
        candidates,
        now,
        limit,
    )

    if not distributed_enabled():
        return expected

    if not SLOTS.acquire(blocking=False):
        raise SchedulerUnavailable("Scheduler busy")

    try:
        actual = exchange({
            "operation": "select_due",
            "candidates": candidates,
            "now": now,
            "limit": limit,
        })

        if encode(actual) != encode(expected):
            raise ValueError("Scheduler response mismatch")

        return expected

    except (
        OSError, ValueError, TypeError, KeyError,
        UnicodeError, RecursionError,
    ):
        raise SchedulerUnavailable(
            "Scheduler unavailable"
        ) from None

    finally:
        SLOTS.release()


def health():
    result = exchange({"operation": "health"})

    if encode(result) != encode({
        "status": "ok",
        "version": 1,
    }):
        raise RuntimeError("Scheduler unhealthy")


if __name__ == "__main__":
    health()
