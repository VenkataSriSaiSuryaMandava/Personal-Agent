"""On-demand job-board refresh with snapshot preservation."""

import os
import time

from threading import Lock

from aegis.schemas.discovery import (
    JobSourceInput,
    CACHE_TTL,
)

from aegis.services.job_fetcher import (
    fetch_jobs,
    SourceFetchFailed,
    SourceBoardLimited,
    SourceDataRejected,
    SourceFetchBusy,
)

from aegis.security.request_storage import public_runtime
from aegis.storage import discovery as storage
from aegis.storage.database import DATABASE_PATH
from aegis.storage.settings import load_settings
from aegis.storage.provider_throttle import (
    PROVIDER_INTERVALS,
    ProviderCooldown,
    reserve_provider_request,
)


class DiscoveryStopped(Exception):
    pass


def require_discovery_enabled(path):
    if (
        os.getenv("AEGIS_EMERGENCY_STOP", "0") != "0"
        or load_settings(path).settings.emergency_stop
    ):
        raise DiscoveryStopped()


REFRESH_LOCK = Lock()
ACTIVE_REFRESHES = set()

MIN_REFRESH_INTERVAL = 60


def refresh_source(
    user_id,
    identifier,
    path=DATABASE_PATH,
    *,
    force=False,
    expected_revision=None,
    before_write=None,
    owner_authorized=False,
    requested_posting=None,
):
    if type(force) is not bool:
        raise ValueError("Invalid refresh option")

    key = (str(path), user_id, identifier)

    with REFRESH_LOCK:
        if key in ACTIVE_REFRESHES:
            raise SourceFetchBusy()

        ACTIVE_REFRESHES.add(key)

    try:
        row = storage.get_source(
            user_id, identifier, path,
        )

        if expected_revision is not None:
            storage.check_revision(row, expected_revision)

        if not row["enabled"]:
            raise storage.SourceConflict(
                "Source disabled"
            )

        if row["provider"] in PROVIDER_INTERVALS and (
            owner_authorized is not True
            or public_runtime()
            or os.getenv("AEGIS_PUBLIC_DEMO") == "1"
        ):
            raise DiscoveryStopped()

        now = int(time.time())
        success = row["last_success_at"]
        attempted = row["last_attempt_at"]

        if (
            not force
            and success is not None
            and 0 <= now - success < CACHE_TTL
        ):
            return {
                "result": "cached",
                "refreshed_at": success,
            }

        if (
            attempted is not None
            and 0 <= now - attempted
            < MIN_REFRESH_INTERVAL
        ):
            return {
                "result": "cooldown",
                "refreshed_at": success,
            }

        revision = row["revision"]

        source = JobSourceInput(
            provider=row["provider"],
            board=row["board"],
            company=row["company"],
            enabled=bool(row["enabled"]),
        )

        try:
            if before_write is not None:
                before_write()

            require_discovery_enabled(path)

            if source.provider in PROVIDER_INTERVALS:
                # Fail closed unless the trusted runtime
                # explicitly establishes Owner authorization.
                if (
                    owner_authorized is not True
                    or public_runtime()
                    or os.getenv("AEGIS_PUBLIC_DEMO") == "1"
                ):
                    raise DiscoveryStopped()

                try:
                    reserve_provider_request(
                        source.provider, path,
                    )
                except ProviderCooldown:
                    return {
                        "result": "cooldown",
                        "refreshed_at": success,
                    }

                if before_write is not None:
                    before_write()

                require_discovery_enabled(path)

            from aegis.services.job_search_filters import us_eligible
            from aegis.storage.database import connect

            with connect(path) as connection:
                imported = {
                    item["external_id"] for item in connection.execute("""
                        SELECT DISTINCT external_id FROM job_import_references
                        WHERE user_id = ? AND provider = ? AND board = ?
                    """, (user_id, source.provider, source.board))
                }
            listings = [
                item for item in fetch_jobs(source)
                if item.external_id == requested_posting
                or item.external_id in imported
                or us_eligible(item.location)
            ]

        except SourceFetchFailed as exc:
            reason = "provider_unavailable"
            result = "failed"

            if isinstance(exc, SourceBoardLimited):
                reason = "board_limit"
                result = "limited"
            elif isinstance(exc, SourceDataRejected):
                reason = "response_rejected"

            if before_write is not None:
                before_write()

            storage.record_refresh_failure(
                user_id, identifier,
                revision, result, path,
            )

            return {
                "result": result,
                "reason": reason,
                "refreshed_at": success,
            }

        if before_write is not None:
            before_write()

        require_discovery_enabled(path)

        try:
            return storage.cache_snapshot(
                user_id,
                identifier,
                revision,
                listings,
                path,
            )

        except storage.CacheLimitReached:
            storage.record_refresh_failure(
                user_id, identifier,
                revision, "limited", path,
            )

            return {
                "result": "limited",
                "reason": "cache_limit",
                "refreshed_at": success,
            }

    finally:
        with REFRESH_LOCK:
            ACTIVE_REFRESHES.discard(key)
