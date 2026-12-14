"""Bounded private Career processing protocol."""

from aegis.distributed.career_engine import assess, describe
from aegis.distributed.memory_protocol import encode


ADDRESS = "/career-ipc/career.sock"
MAX_REQUEST = 2000000
MAX_RESPONSE = 1000000


def process(payload):
    if type(payload) is not dict:
        raise ValueError("Invalid Career request")

    if payload == {"operation": "health"}:
        return {"status": "ok", "version": 1}

    if payload == {"operation": "describe"}:
        return describe()

    return assess(payload)
