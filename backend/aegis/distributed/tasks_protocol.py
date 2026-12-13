"""Private bounded task validation protocol."""

from aegis.distributed.tasks_engine import (
    describe,
    prepare,
)

from aegis.distributed.memory_protocol import (
    encode,
    receive,
)


ADDRESS = "/tasks-ipc/tasks.sock"
MAX_REQUEST = 400000
MAX_RESPONSE = 400000


def process(payload):
    if type(payload) is not dict:
        raise ValueError("Invalid task request")

    if payload == {"operation": "health"}:
        return {"status": "ok", "version": 1}

    if payload == {"operation": "describe"}:
        return describe()

    if set(payload) != {
        "operation",
        "record",
        "expected_revision",
    }:
        raise ValueError("Unexpected task fields")

    return prepare(
        payload["operation"],
        payload["record"],
        payload["expected_revision"],
    )
