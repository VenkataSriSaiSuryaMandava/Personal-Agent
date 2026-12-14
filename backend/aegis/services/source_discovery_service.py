"""Owner-scoped dynamic source discovery preview."""

import os

from aegis.security.request_storage import public_runtime
from aegis.services.job_refresh import require_discovery_enabled
from aegis.services.source_discovery import discover_sources
from aegis.services.discovery_seed import PUBLIC_BOARD_REFERENCES
from aegis.storage import discovery
from aegis.storage.database import DATABASE_PATH


def preview_sources(
    user_id,
    urls,
    check_session,
    path=DATABASE_PATH,
    *,
    include_seed=False,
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
            raise PermissionError("Source discovery unavailable")

        require_discovery_enabled(path)

    authorize()

    if type(urls) is not list:
        raise ValueError("Invalid source references")

    if type(include_seed) is not bool:
        raise ValueError("Invalid discovery option")

    selected = list(urls)

    if include_seed:
        selected.extend(PUBLIC_BOARD_REFERENCES)

    configured = discovery.list_sources(user_id, path)

    result = discover_sources(
        selected,
        configured=configured,
    )

    authorize()

    return {
        **result,
        "configured_count": len(configured),
        "network_requests": 0,
        "sources_created": 0,
        "sources_enabled": 0,
        "verification_required": True,
    }
