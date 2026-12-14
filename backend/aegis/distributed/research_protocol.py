"""Bounded private Research processing protocol."""

from aegis.distributed.research_engine import (
    describe,
    summarize,
)

from aegis.distributed.memory_protocol import encode


ADDRESS = "/research-ipc/research.sock"
MAX_REQUEST = 65536
MAX_RESPONSE = 65536


def process(payload):
    if type(payload) is not dict:
        raise ValueError("Invalid Research request")

    if payload == {"operation": "health"}:
        return {"status": "ok", "version": 1}

    if payload == {"operation": "describe"}:
        return describe()

    if set(payload) != {
        "operation",
        "version",
        "source",
        "count",
        "modes",
        "departments",
        "now",
    }:
        raise ValueError("Unexpected Research fields")

    if (
        payload["operation"] != "company_summary"
        or type(payload["version"]) is not int
        or payload["version"] != 1
    ):
        raise ValueError("Unsupported Research contract")

    return {
        "version": 1,
        "result": summarize(
            payload["source"],
            payload["count"],
            payload["modes"],
            payload["departments"],
            payload["now"],
        ),
        "external_execution_authorized": False,
    }
