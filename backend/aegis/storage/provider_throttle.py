"""Persistent provider-specific synchronization limits."""

import time
from types import MappingProxyType

from aegis.storage.database import connect


PROVIDER_INTERVALS = MappingProxyType({
    "jobicy": 3600,
    "remoteok": 3600,
    "wwr": 3600,
})


class ProviderCooldown(Exception):
    pass


def reserve_provider_request(provider, path):
    interval = PROVIDER_INTERVALS.get(provider)

    if interval is None:
        raise ValueError("Unknown throttled provider")

    now = int(time.time())

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT last_attempt_at
            FROM discovery_provider_throttle
            WHERE provider = ?
        """, (provider,)).fetchone()

        if row is not None:
            elapsed = now - row["last_attempt_at"]

            # Clock rollback must not bypass throttling.
            if elapsed < interval:
                raise ProviderCooldown()

        connection.execute("""
            INSERT INTO discovery_provider_throttle (
                provider, last_attempt_at
            )
            VALUES (?, ?)
            ON CONFLICT(provider) DO UPDATE SET
                last_attempt_at = excluded.last_attempt_at
        """, (provider, now))
