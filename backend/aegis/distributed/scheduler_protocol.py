"""Private bounded Scheduler protocol."""

from aegis.distributed.scheduler_engine import (
    describe,
    select_due,
)


ADDRESS = "/scheduler-ipc/scheduler.sock"
MAX_REQUEST = 65536
MAX_RESPONSE = 65536


def process(payload):
    if type(payload) is not dict:
        raise ValueError("Invalid Scheduler request")

    if payload == {"operation": "health"}:
        return {"status": "ok", "version": 1}

    if payload == {"operation": "describe"}:
        return describe()

    if (
        set(payload) != {
            "operation",
            "candidates",
            "now",
            "limit",
        }
        or payload["operation"] != "select_due"
    ):
        raise ValueError("Unsupported Scheduler operation")

    return select_due(
        payload["candidates"],
        payload["now"],
        payload["limit"],
    )
