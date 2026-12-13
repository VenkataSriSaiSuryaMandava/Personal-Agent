"""Owner-controlled validation of task worker responses."""

import os
import socket
import time

from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer
from aegis.distributed.tasks_engine import prepare, describe
from aegis.distributed.tasks_protocol import (
    ADDRESS,
    MAX_REQUEST,
    MAX_RESPONSE,
    encode,
)

from aegis.distributed.tasks_stream import (
    DEADLINE_SECONDS,
    remaining,
    receive as receive_frame,
    send as send_frame,
)
from aegis.schemas.workspaces import WorkspaceRecord


SLOTS = BoundedSemaphore(2)


class TasksUnavailable(RuntimeError):
    pass


def exchange(payload, address=ADDRESS):
    deadline = time.monotonic() + DEADLINE_SECONDS

    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(remaining(deadline))
        connection.connect(address)

        check_peer(connection)

        send_frame(
            connection,
            payload,
            deadline,
            MAX_REQUEST,
        )

        return receive_frame(
            connection,
            deadline,
            MAX_RESPONSE,
        )


def distributed_enabled():
    mode = os.getenv("AEGIS_TASKS_SERVICE", "0")

    if mode == "0":
        return False

    if (
        mode != "1"
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
    ):
        raise TasksUnavailable("Tasks service unavailable")

    return True


def verified(payload, expected):
    if not SLOTS.acquire(blocking=False):
        raise TasksUnavailable("Tasks service busy")

    try:
        result = exchange(payload)

        if encode(result) != encode(expected):
            raise ValueError("Task response mismatch")

        return expected

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        UnicodeError,
    ):
        raise TasksUnavailable(
            "Tasks service unavailable"
        ) from None

    finally:
        SLOTS.release()


def prepare_task(operation, record, revision=None):
    if not isinstance(record, WorkspaceRecord):
        raise ValueError("Invalid task record")

    payload = record.model_dump(mode="json")

    expected = prepare(
        operation,
        payload,
        revision,
    )

    if distributed_enabled():
        verified(
            {
                "operation": operation,
                "record": payload,
                "expected_revision": revision,
            },
            expected,
        )

    return WorkspaceRecord.model_validate(
        expected["record"]
    )


def lifecycle():
    expected = describe()

    if distributed_enabled():
        return verified(
            {"operation": "describe"},
            expected,
        )

    return expected


def health():
    expected = {"status": "ok", "version": 1}

    if encode(exchange(
        {"operation": "health"}
    )) != encode(expected):
        raise RuntimeError("Tasks service unhealthy")


if __name__ == "__main__":
    health()
