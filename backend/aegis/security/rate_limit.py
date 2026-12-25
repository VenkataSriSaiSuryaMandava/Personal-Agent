import sqlite3
import time

from pathlib import Path
from typing import Callable

from aegis.storage.database import (
    DATABASE_PATH,
    connect,
)


DEFAULT_RPM = 3
DEFAULT_RPD = 30

GEMINI_RPM = 15
GEMINI_RPD = 500

# Previously reviewed provider allowance, not live usage.
GEMINI_REVIEWED_INPUT_TPM = 250_000

# Conservative local input-size budget.
GEMINI_MAX_PROMPT_BYTES = 16_000


class RateLimitExceeded(Exception):
    pass


class UsageStorageUnavailable(Exception):
    pass


def reserve_usage(connection, now, *, quota_group="gemini", per_minute=DEFAULT_RPM, per_day=DEFAULT_RPD):
    """Reserve a reviewed upstream quota inside a caller-owned write transaction."""
    if not connection.in_transaction:
        raise UsageStorageUnavailable("Usage transaction required")
    if (
        not isinstance(quota_group, str) or not quota_group or len(quota_group) > 128
        or type(per_minute) is not int or type(per_day) is not int
        or not 0 < per_minute <= per_day
    ):
        raise UsageStorageUnavailable("Invalid upstream quota policy")
    minute_start = now - 60
    day_start = now - 86400
    connection.execute(
        """
        DELETE FROM api_usage
        WHERE created_at <= ?
        """,
        (day_start,),
    )

    daily_count = connection.execute(
        """
        SELECT COUNT(*)
        FROM api_usage
        WHERE provider = ?
        """,
        (quota_group,),
    ).fetchone()[0]

    minute_count = connection.execute(
        """
        SELECT COUNT(*)
        FROM api_usage
        WHERE provider = ?
        AND created_at > ?
        """,
        (quota_group, minute_start),
    ).fetchone()[0]

    if minute_count >= per_minute:
        raise RateLimitExceeded(
            "Per-minute limit reached"
        )

    if daily_count >= per_day:
        raise RateLimitExceeded(
            "Daily limit reached"
        )

    connection.execute(
        """
        INSERT INTO api_usage (
            provider,
            created_at
        )
        VALUES (?, ?)
        """,
        (quota_group, now),
    )



class PersistentRateLimiter:

    def __init__(
        self,
        path: Path = DATABASE_PATH,
        clock: Callable[[], float] = time.time,
    ):
        self.path = path
        self.clock = clock

    def acquire(self, *, enforce=False) -> None:

        # Optional application-level AI usage limits.
        import os

        if not enforce and os.getenv("AEGIS_UNLIMITED_AI") == "1":
            return


        now = int(self.clock())

        try:
            with connect(self.path) as connection:
                connection.execute("BEGIN IMMEDIATE")
                reserve_usage(connection, now)

        except RateLimitExceeded:
            raise

        except (sqlite3.Error, OSError) as error:
            raise UsageStorageUnavailable(
                "Usage storage unavailable"
            ) from None
