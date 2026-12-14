"""Bounded private discovery capacity.

Guest limits remain unchanged.
These are storage limits, not achieved coverage.
"""

import os

from aegis.security.request_storage import public_runtime
from aegis.schemas.discovery import (
    MAX_SOURCES,
    MAX_CACHE_BYTES,
)


OWNER_MAX_SOURCES = 2000
OWNER_MAX_CACHE_BYTES = 512 * 1024 * 1024


def private_owner(user_id):
    return (
        type(user_id) is int
        and user_id == 1
        and not public_runtime()
        and os.getenv("AEGIS_RUNTIME_MODE") == "private"
        and os.getenv("AEGIS_DEMO_MODE", "0") == "0"
        and os.getenv("AEGIS_PUBLIC_DEMO", "0") == "0"
    )


def source_limit(user_id):
    return (
        OWNER_MAX_SOURCES
        if private_owner(user_id)
        else MAX_SOURCES
    )


def cache_limit(user_id):
    return (
        OWNER_MAX_CACHE_BYTES
        if private_owner(user_id)
        else MAX_CACHE_BYTES
    )
