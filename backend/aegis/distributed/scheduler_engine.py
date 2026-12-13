"""Bounded scheduling decisions.

The Scheduler selects eligible workflow references.
It cannot authorize or execute workflows.
"""

from uuid import UUID

from aegis.distributed.assistant_engine import WORKFLOW_TOOLS


MAX_CANDIDATES = 100
MAX_BATCH = 10
MAX_TIMESTAMP = 253402300799


def describe():
    return {
        "version": 1,
        "maximum_candidates": MAX_CANDIDATES,
        "maximum_batch": MAX_BATCH,
        "execution_authorized": False,
        "authority": "owner_backend",
    }


def timestamp(value):
    if (
        type(value) is not int
        or not 0 <= value <= MAX_TIMESTAMP
    ):
        raise ValueError("Invalid timestamp")

    return value


def select_due(candidates, now, limit=10):
    timestamp(now)

    if (
        type(limit) is not int
        or not 1 <= limit <= MAX_BATCH
    ):
        raise ValueError("Invalid scheduling limit")

    if (
        type(candidates) is not list
        or len(candidates) > MAX_CANDIDATES
    ):
        raise ValueError("Invalid candidate count")

    eligible = []
    seen = set()

    for item in candidates:
        if (
            type(item) is not dict
            or set(item) != {
                "id",
                "workflow_type",
                "status",
                "available_at",
                "revision",
                "attempt_count",
                "cancellation_requested",
            }
        ):
            raise ValueError("Invalid scheduling candidate")

        identifier = item["id"]

        if (
            type(identifier) is not str
            or str(UUID(identifier)) != identifier
            or identifier in seen
        ):
            raise ValueError("Invalid workflow identifier")

        seen.add(identifier)

        if (
            type(item["workflow_type"]) is not str
            or item["workflow_type"] not in WORKFLOW_TOOLS
        ):
            raise ValueError("Unknown workflow type")

        if (
            type(item["status"]) is not str
            or item["status"] not in {
                "queued",
                "running",
                "waiting_approval",
                "executing",
                "completed",
                "failed",
                "cancelled",
                "uncertain",
            }
        ):
            raise ValueError("Invalid workflow status")

        timestamp(item["available_at"])

        if (
            type(item["revision"]) is not int
            or not 1 <= item["revision"] <= 9007199254740991
            or type(item["attempt_count"]) is not int
            or not 0 <= item["attempt_count"] <= 3
            or type(item["cancellation_requested"]) is not bool
        ):
            raise ValueError("Invalid workflow state")

        if (
            item["status"] == "queued"
            and item["available_at"] <= now
            and item["attempt_count"] < 3
            and not item["cancellation_requested"]
        ):
            eligible.append(item)

    eligible.sort(
        key=lambda item: (
            item["available_at"],
            item["id"],
        )
    )

    return {
        "version": 1,
        "evaluated_at": now,
        "selected": [
            {
                "id": item["id"],
                "revision": item["revision"],
                "available_at": item["available_at"],
            }
            for item in eligible[:limit]
        ],
        "execution_authorized": False,
    }
