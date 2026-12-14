"""Owner-controlled incremental public source discovery."""

import os

from aegis.security.request_storage import public_runtime
from aegis.services.job_refresh import require_discovery_enabled
from aegis.services.source_discovery import discover_sources
from aegis.services import web_source_index
from aegis.storage import discovery
from aegis.storage.database import DATABASE_PATH


def discover_live_sources(
    user_id,
    collection,
    host,
    page,
    check_session,
    path=DATABASE_PATH,
):
    def authorize():
        check_session()

        if (
            type(user_id) is not int
            or user_id != 1
            or public_runtime()
            or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
            or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        ):
            raise PermissionError(
                "Live source discovery unavailable"
            )

        require_discovery_enabled(path)

    authorize()

    if collection is None:
        selected = web_source_index.latest_collection(
            authorize
        )

        authorize()

        return {
            "status": "collection_discovered",
            "collection": selected,
            "network_requests": 1,
            "sources_created": 0,
            "sources_enabled": 0,
            "retry_after_seconds": (
                web_source_index.MIN_INTERVAL
            ),
        }

    indexed = web_source_index.discover_page(
        collection,
        host,
        page,
        authorize,
    )

    configured = discovery.list_sources(
        user_id, path,
    )

    candidates = discover_sources(
        indexed["references"],
        configured=configured,
    )

    authorize()

    return {
        "status": "complete",
        "collection": collection,
        "host": host,
        "page": page,
        "archive_rows": indexed["archive_rows"],
        "rejected_rows": indexed["rejected_rows"],
        "truncated": indexed["truncated"],
        "archive_only": True,
        "coverage_complete": False,
        "live_jobs_verified": 0,
        "next_page_candidate": indexed[
            "next_page_candidate"
        ],
        "network_requests": 1,
        "sources_created": 0,
        "sources_enabled": 0,
        "retry_after_seconds": (
            web_source_index.MIN_INTERVAL
        ),
        **candidates,
    }
