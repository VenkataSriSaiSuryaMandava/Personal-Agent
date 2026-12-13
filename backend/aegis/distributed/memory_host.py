"""Owner-controlled memory worker client."""

import os
import socket
from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer
from aegis.distributed.memory_engine import select_candidates
from aegis.distributed.memory_protocol import (
    ADDRESS,
    MAX_REQUEST,
    MAX_RESPONSE,
    encode,
    receive,
)
from aegis.security.gateway import ProviderUnavailable


SLOTS = BoundedSemaphore(2)


def exchange(request, address=ADDRESS):
    raw = encode(request) + bytes([10])

    if len(raw) > MAX_REQUEST:
        raise ProviderUnavailable("Memory request too large")

    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(5)
        connection.connect(address)

        check_peer(connection)

        connection.sendall(raw)

        with connection.makefile("rb") as stream:
            return receive(stream, MAX_RESPONSE)


def rank(query, candidates, limit):
    # Preserve an independent trusted calculation for
    # exact response verification during initial rollout.
    expected = select_candidates(
        query, candidates, limit,
    )

    mode = os.getenv("AEGIS_MEMORY_SERVICE", "0")

    if mode == "0":
        return expected

    if (
        mode != "1"
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
    ):
        raise ProviderUnavailable("Memory service unavailable")

    if not SLOTS.acquire(blocking=False):
        raise ProviderUnavailable("Memory service busy")

    try:
        response = exchange({
            "operation": "rank",
            "query": query,
            "candidates": candidates,
            "limit": limit,
        })

        # Canonical serialization distinguishes booleans
        # and integers, unlike ordinary Python equality.
        if encode(response) != encode({
            "matches": expected,
        }):
            raise ValueError("Invalid memory response")

        return expected

    except (
        OSError, ValueError, TypeError,
        KeyError, RecursionError, UnicodeError,
    ):
        raise ProviderUnavailable(
            "Memory service unavailable",
        ) from None

    finally:
        SLOTS.release()


def health():
    if exchange({
        "operation": "health",
    }) != {"status": "ok"}:
        raise RuntimeError("Memory service unhealthy")


if __name__ == "__main__":
    health()
