"""Verified Owner-side Career processing."""

import os
import time
import socket

from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer

from aegis.distributed.career_engine import (
    assess,
    project,
)

from aegis.distributed.career_protocol import (
    ADDRESS,
    MAX_REQUEST,
    MAX_RESPONSE,
    encode,
)

from aegis.distributed.career_stream import (
    DEADLINE_SECONDS,
    remaining,
    receive,
    send,
)

from aegis.schemas.matching import MatchResult


SLOTS = BoundedSemaphore(2)


class CareerUnavailable(RuntimeError):
    pass


def distributed_enabled():
    mode = os.getenv("AEGIS_CAREER_SERVICE", "0")

    if mode == "0":
        return False

    if (
        mode != "1"
        or os.getenv("AEGIS_RUNTIME_MODE") != "private"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
    ):
        raise CareerUnavailable("Career service unavailable")

    return True


def exchange(payload, address=ADDRESS):
    deadline = time.monotonic() + DEADLINE_SECONDS

    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(remaining(deadline))
        connection.connect(address)

        check_peer(connection)

        send(connection, payload, deadline, MAX_REQUEST)

        return receive(
            connection,
            deadline,
            MAX_RESPONSE,
        )


def match_career(
    profile,
    job,
    resume_text="",
    *,
    resume_only=False,
):
    mode = distributed_enabled()

    if not SLOTS.acquire(blocking=False):
        raise CareerUnavailable("Career service busy")

    try:
        payload = project(
            profile,
            job,
            resume_text,
            resume_only=resume_only,
        )

        if mode:
            from aegis.distributed.career_mcp_host import invoke

            expected = invoke(
                "career-assessment",
                {
                    name: payload[name]
                    for name in (
                        "profile", "job",
                        "resume_text", "resume_only",
                    )
                },
            )

        else:
            expected = assess(payload)

        return MatchResult.model_validate(
            expected["result"]
        )

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        UnicodeError,
    ):
        raise CareerUnavailable(
            "Career service unavailable"
        ) from None

    finally:
        SLOTS.release()


def health():
    expected = {"status": "ok", "version": 1}

    if encode(exchange(
        {"operation": "health"}
    )) != encode(expected):
        raise CareerUnavailable("Career service unhealthy")


if __name__ == "__main__":
    health()
