"""Explicit search-to-import orchestration.

One grounded provider request followed by bounded retrieval.
No automatic retry, scheduling or application submission.
"""

from aegis.services.grounded_discovery_service import (
    execute_search,
)
from aegis.services.grounded_job_ingestion import (
    ingest_grounded_results,
)
from aegis.services.grounded_job_search import decode_result


RESULT_FIELDS = (
    "status",
    "references",
    "reported_search_queries",
    "verified_jobs",
    "availability_verified",
    "billing_verified",
)


def discover_jobs(
    user_id,
    query,
    path,
    *,
    approved,
    check_session,
    import_limit=5,
):
    if approved is not True:
        raise PermissionError(
            "Explicit discovery approval required"
        )

    if (
        type(import_limit) is not int
        or not 1 <= import_limit <= 5
    ):
        raise ValueError("Invalid import limit")

    check_session()

    search = execute_search(
        user_id,
        query,
        path,
        approved=approved,
        check_session=check_session,
    )

    selected = {
        field: search[field]
        for field in RESULT_FIELDS
    }

    check_session()

    imported = ingest_grounded_results(
        user_id,
        selected,
        path,
        check_session=check_session,
        approved=approved,
        limit=import_limit,
    )

    check_session()

    return {
        **imported,
        "model": search["model"],
        "usage": search["usage"],
        "provider_requests": search[
            "provider_requests"
        ],
        "reported_search_queries": search[
            "reported_search_queries"
        ],
        "billing_verified": False,
        "private_resume_transmitted": False,
    }
