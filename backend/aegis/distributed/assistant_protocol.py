"""Bounded local orchestration protocol."""

import json
import time

from aegis.distributed.assistant_engine import (
    catalog,
    plan,
)


ADDRESS = "/assistant-ipc/assistant.sock"
MAX_MESSAGE = 16384
DEADLINE = 3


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
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")


def send(connection, value):
    body = encode(value) + bytes([10])

    if len(body) > MAX_MESSAGE:
        raise ValueError("Message too large")

    connection.settimeout(DEADLINE)
    connection.sendall(body)


def receive(connection):
    expires = time.monotonic() + DEADLINE
    body = bytearray()

    while len(body) < MAX_MESSAGE:
        remaining = expires - time.monotonic()

        if remaining <= 0:
            raise TimeoutError("Message deadline exceeded")

        connection.settimeout(remaining)

        chunk = connection.recv(
            min(4096, MAX_MESSAGE - len(body)),
        )

        if not chunk:
            raise ValueError("Incomplete message")

        body.extend(chunk)

        if bytes([10]) in chunk:
            if (
                body.count(bytes([10])) != 1
                or not body.endswith(bytes([10]))
            ):
                raise ValueError("Invalid framing")

            return json.loads(
                body.decode("utf-8"),
                object_pairs_hook=unique,
            )

    raise ValueError("Message too large")


def process(payload):
    if type(payload) is not dict:
        raise ValueError("Invalid request")

    if payload == {"operation": "health"}:
        return {"status": "ok", "version": 1}

    if payload == {"operation": "catalog"}:
        return {"tools": catalog()}

    if (
        set(payload) != {
            "operation",
            "workflow_type",
            "capability",
            "version",
        }
        or payload["operation"] != "plan"
    ):
        raise ValueError("Unsupported operation")

    return plan(
        payload["workflow_type"],
        payload["capability"],
        payload["version"],
    )
