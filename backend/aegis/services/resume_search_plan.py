"""Prepare an Owner-reviewed public search plan locally."""

from aegis.schemas.career import CareerProfile
from aegis.services.discovery_capacity import private_owner
from aegis.services.job_refresh import require_discovery_enabled
from aegis.services.job_search_queries import build_queries
from aegis.services.resume_discovery import (
    load_evidence,
    evidence_version,
    resume_search,
)


def prepare_search_plan(
    user_id,
    path,
    *,
    check_session,
):
    def authorize():
        check_session()

        if not private_owner(user_id):
            raise PermissionError("Owner access required")

        require_discovery_enabled(path)

    authorize()

    snapshot, resume = load_evidence(user_id, path)

    if resume is None or not resume["extracted_text"].strip():
        return {
            "status": "resume_required",
            "queries": [],
            "network_requests": 0,
        }

    profile = CareerProfile.model_validate(
        snapshot["profile"]
    )

    roles, _, _ = resume_search(
        profile,
        resume["extracted_text"],
    )

    plan = build_queries(roles)

    authorize()

    if evidence_version(
        snapshot, resume,
    ) != evidence_version(
        *load_evidence(user_id, path),
    ):
        return {
            "status": "evidence_changed",
            "queries": [],
            "network_requests": 0,
        }

    authorize()

    return {
        **plan,
        "status": (
            "ready"
            if plan["queries"]
            else "roles_required"
        ),
    }
