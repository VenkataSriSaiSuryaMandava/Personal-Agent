"""Owner-controlled Research processing."""

import os
import time
import socket

from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer

from aegis.distributed.research_protocol import (
    ADDRESS,
    MAX_REQUEST,
    MAX_RESPONSE,
    encode,
    process,
)

from aegis.distributed.research_stream import (
    DEADLINE_SECONDS,
    remaining,
    receive,
    send,
)


SLOTS = BoundedSemaphore(2)


class ResearchUnavailable(RuntimeError):
    pass


def distributed_enabled():
    mode = os.getenv("AEGIS_RESEARCH_SERVICE", "0")

    if mode == "0":
        return False

    if (
        mode != "1"
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
    ):
        raise ResearchUnavailable("Research unavailable")

    return True


def exchange(payload, address=ADDRESS):
    if (
        type(payload) is dict
        and payload.get("operation") == "company_summary"
    ):
        if (
            set(payload) != {
                "operation", "version", "source",
                "count", "modes", "departments", "now",
            }
            or type(payload["version"]) is not int
            or payload["version"] != 1
        ):
            raise ValueError("Invalid Research contract")

        from aegis.distributed.research_mcp_host import invoke

        return invoke(
            "company-research",
            {
                key: payload[key]
                for key in (
                    "source", "count", "modes",
                    "departments", "now",
                )
            },
            address,
        )

    return raw_exchange(payload, address)


def raw_exchange(payload, address=ADDRESS):
    deadline = time.monotonic() + DEADLINE_SECONDS

    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(remaining(deadline))
        connection.connect(address)

        check_peer(connection)

        send(connection, payload, deadline, MAX_REQUEST)

        return receive(
            connection, deadline, MAX_RESPONSE,
        )


def company_summary(
    source, count, modes, departments, now,
):
    mode = distributed_enabled()

    if not SLOTS.acquire(blocking=False):
        raise ResearchUnavailable("Research service busy")

    try:
        payload = {
            "operation": "company_summary",
            "version": 1,
            "source": dict(source),
            "count": count,
            "modes": [dict(row) for row in modes],
            "departments": [dict(row) for row in departments],
            "now": now,
        }

        expected = process(payload)

        if mode:
            actual = exchange(payload)

            if encode(actual) != encode(expected):
                raise ValueError("Research response mismatch")

        return expected["result"]

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        UnicodeError,
    ):
        raise ResearchUnavailable(
            "Research service unavailable"
        ) from None

    finally:
        SLOTS.release()


def health():
    expected = {"status": "ok", "version": 1}

    if encode(exchange(
        {"operation": "health"}
    )) != encode(expected):
        raise ResearchUnavailable("Research service unhealthy")


if __name__ == "__main__":
    health()
