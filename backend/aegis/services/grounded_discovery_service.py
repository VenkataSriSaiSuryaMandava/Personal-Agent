"""Execute one bounded resume-driven grounded search."""

import os

from aegis.distributed.dynamic_inference import remote_reviewed
from aegis.models.registry import resolve_model
from aegis.security.gateway import GatewayDenied
from aegis.security.runtime_controls import RuntimeControls
from aegis.security.rate_limit import PersistentRateLimiter
from aegis.services.discovery_capacity import private_owner
from aegis.services.grounded_job_search import decode_result
from aegis.services.job_refresh import require_discovery_enabled
from aegis.services.job_search_queries import validate_query
from aegis.services.resume_search_plan import prepare_search_plan


def execute_search(
    user_id,
    query,
    path,
    *,
    approved,
    check_session,
):
    def authorize():
        check_session()

        if (
            approved is not True
            or not private_owner(user_id)
            or os.getenv("AEGIS_GROUNDED_SEARCH", "0") != "1"
            or os.getenv("AEGIS_DISTRIBUTED_INFERENCE", "0") != "1"
        ):
            raise GatewayDenied("Grounded search unavailable")

        require_discovery_enabled(path)

    authorize()

    validate_query(query)

    plan = prepare_search_plan(
        user_id,
        path,
        check_session=authorize,
    )

    if (
        plan["status"] != "ready"
        or query not in {
            row["query"]
            for row in plan["queries"]
        }
    ):
        raise GatewayDenied("Search plan changed")

    controls = RuntimeControls(path)
    revision = controls.require_cloud()
    model = resolve_model()

    def recheck():
        authorize()

        if controls.require_cloud() != revision:
            raise GatewayDenied("Cloud settings changed")

        current = prepare_search_plan(
            user_id,
            path,
            check_session=authorize,
        )

        if current != plan:
            raise GatewayDenied("Search evidence changed")

    recheck()

    PersistentRateLimiter(path).acquire(enforce=True)

    recheck()

    response = remote_reviewed(
        "public_job_search_v1",
        "public",
        model,
        query,
        recheck=recheck,
    )

    recheck()

    return {
        **decode_result(response.text),
        "usage": response.usage,
        "provider_requests": 1,
        "model": model,
        "sources_created": 0,
        "jobs_imported": 0,
    }
