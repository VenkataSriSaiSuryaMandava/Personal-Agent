"""Bounded one-request Research IPC transport."""

import json
import time

from aegis.distributed.research_protocol import (
    MAX_REQUEST,
    MAX_RESPONSE,
    encode,
)


DEADLINE_SECONDS = 3


def unique_object(items):
    result = {}

    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON field")

        result[key] = value

    return result


def reject_constant(value):
    raise ValueError("Invalid JSON constant")


def remaining(deadline):
    value = deadline - time.monotonic()

    if value <= 0:
        raise TimeoutError("Research session expired")

    return value


def receive(connection, deadline, limit):
    if limit not in {MAX_REQUEST, MAX_RESPONSE}:
        raise ValueError("Invalid transport limit")

    data = bytearray()

    while True:
        connection.settimeout(remaining(deadline))

        chunk = connection.recv(
            min(8192, limit + 1 - len(data))
        )

        if not chunk:
            raise ValueError("Incomplete Research message")

        data.extend(chunk)

        if len(data) > limit:
            raise ValueError("Research message too large")

        if bytes([10]) in chunk:
            if data.count(10) != 1 or data[-1] != 10:
                raise ValueError("Unexpected trailing data")

            result = json.loads(
                data[:-1].decode("utf-8"),
                object_pairs_hook=unique_object,
                parse_constant=reject_constant,
            )

            remaining(deadline)

            return result


def send(connection, payload, deadline, limit):
    raw = encode(payload) + bytes([10])

    if len(raw) > limit:
        raise ValueError("Research message too large")

    connection.settimeout(remaining(deadline))
    connection.sendall(raw)

    remaining(deadline)
