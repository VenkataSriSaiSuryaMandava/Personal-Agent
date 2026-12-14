"""Explicit Owner-controlled discovery ingestion.

No unbounded scraping, automatic retries or recurring execution.
"""

from threading import BoundedSemaphore

from aegis.services.discovery_capacity import private_owner
from aegis.services.discovery_seed import PUBLIC_BOARD_REFERENCES
from aegis.services.job_refresh import (
    refresh_source,
    require_discovery_enabled,
)
from aegis.services.job_fetcher import SourceFetchBusy
from aegis.services.source_discovery import discover_sources
from aegis.storage import discovery
from aegis.storage.discovered_sources import register_sources


SLOT = BoundedSemaphore(1)

MAX_REFRESH_BATCH = 5


class DiscoveryBusy(RuntimeError):
    pass


def ingest_sources(
    user_id,
    urls,
    check_session,
    path,
    *,
    include_seed=False,
    refresh_limit=5,
):
    def authorize():
        check_session()

        if not private_owner(user_id):
            raise PermissionError("Owner access required")

        require_discovery_enabled(path)

    authorize()

    if (
        type(urls) is not list
        or type(include_seed) is not bool
        or type(refresh_limit) is not int
        or not 0 <= refresh_limit <= MAX_REFRESH_BATCH
    ):
        raise ValueError("Invalid ingestion request")

    selected = list(urls)

    if include_seed:
        selected.extend(PUBLIC_BOARD_REFERENCES)

    if not SLOT.acquire(blocking=False):
        raise DiscoveryBusy("Discovery ingestion busy")

    try:
        registration = register_sources(
            user_id,
            selected,
            path,
            check_permission=authorize,
        )

        discovered = discover_sources(selected)

        identities = {
            (row["provider"], row["board"])
            for row in discovered["sources"]
        }

        configured = discovery.list_sources(
            user_id, path,
        )

        candidates = [
            row for row in configured
            if row["enabled"]
            and not row.get("import_only", False)
            and (
                row["provider"],
                row["board"].lower()
                if row["provider"] == "ashby"
                else row["board"],
            ) in identities
        ]

        candidates.sort(key=lambda row: (
            row["last_success_at"] or 0,
            row["last_attempt_at"] or 0,
            row["id"],
        ))

        outcomes = {}
        retrieved = 0
        attempted = 0

        for row in candidates[:refresh_limit]:
            authorize()

            try:
                result = refresh_source(
                    user_id,
                    row["id"],
                    path,
                    expected_revision=row["revision"],
                    before_write=authorize,
                    owner_authorized=True,
                )

                outcome = result["result"]

                if outcome == "success":
                    retrieved += result.get("count", 0)

            except SourceFetchBusy:
                outcome = "busy"

            except (
                discovery.SourceConflict,
                discovery.SourceNotFound,
            ):
                outcome = "changed"

            attempted += 1

            outcomes[outcome] = (
                outcomes.get(outcome, 0) + 1
            )

        authorize()

        return {
            "status": "complete",
            "new_sources": len(
                registration["registered"]
            ),
            "existing_sources": registration["existing"],
            "disabled_sources": registration["disabled"],
            "import_only_sources": registration["import_only"],
            "capacity_limited": registration["capacity_limited"],
            "selected_sources": len(candidates),
            "sources_attempted": attempted,
            "retrieved_listing_count": retrieved,
            "refresh_outcomes": outcomes,
            "more_sources_available": (
                len(candidates) > refresh_limit
            ),
            "independent_employer_verification": False,
        }

    finally:
        SLOT.release()
