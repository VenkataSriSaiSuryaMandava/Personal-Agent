"""Bounded private IPC contract for memory ranking."""

import json

from aegis.distributed.memory_engine import select_candidates

MAX_REQUEST = 16 * 1024 * 1024
MAX_RESPONSE = 100000
ADDRESS = "/memory-ipc/memory.sock"


def unique(items):
    result = {}

    for key, value in items:
        if key in result:
            raise ValueError("Duplicate field")
        result[key] = value

    return result


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def decode(raw):
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
    )


def process(request):
    if type(request) is not dict:
        raise ValueError("Invalid request")

    if request == {"operation": "health"}:
        return {"status": "ok"}

    if (
        set(request) != {
            "operation", "query", "candidates", "limit",
        }
        or request["operation"] != "rank"
    ):
        raise ValueError("Invalid memory operation")

    return {
        "matches": select_candidates(
            request["query"],
            request["candidates"],
            request["limit"],
        ),
    }


def receive(stream, limit):
    raw = stream.readline(limit + 1)

    if (
        not raw
        or len(raw) > limit
        or not raw.endswith(bytes([10]))
    ):
        raise ValueError("Invalid message size")

    return decode(raw)
