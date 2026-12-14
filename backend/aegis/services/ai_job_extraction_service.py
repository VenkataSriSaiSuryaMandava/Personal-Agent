"""Execute approved public extraction through the signed gateway."""

import os

from aegis.distributed.dynamic_inference import remote_reviewed
from aegis.models.registry import resolve_model
from aegis.security.gateway import GatewayDenied
from aegis.security.runtime_controls import RuntimeControls
from aegis.security.rate_limit import PersistentRateLimiter
from aegis.services.discovery_capacity import private_owner
from aegis.services.job_refresh import require_discovery_enabled
from aegis.services.public_job_evidence import prepare_evidence
from aegis.services.ai_job_extraction import reconstruct


def extract_public_job(
    user_id,
    captured,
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
            or os.getenv(
                "AEGIS_DISTRIBUTED_INFERENCE", "0"
            ) != "1"
        ):
            raise GatewayDenied(
                "Public AI extraction unavailable"
            )

        require_discovery_enabled(path)

    authorize()

    evidence = prepare_evidence(captured)

    controls = RuntimeControls(path)
    revision = controls.require_cloud()
    model = resolve_model()

    def recheck():
        authorize()

        if controls.require_cloud() != revision:
            raise GatewayDenied(
                "Cloud settings changed"
            )

    recheck()

    PersistentRateLimiter(path).acquire(enforce=True)

    recheck()

    response = remote_reviewed(
        "public_job_extraction_v1",
        "public",
        model,
        evidence["prompt"],
        recheck=recheck,
    )

    recheck()

    try:
        result = reconstruct(
            response.text,
            evidence,
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        GatewayDenied,
    ):
        return {
            "status": "validation_failed",
            "candidate": None,
            "usage": response.usage,
            "provider_requests": 1,
            "model": model,
            "availability_verified": False,
        }

    return {
        "status": (
            "candidate_extracted"
            if result is not None
            else "no_job_identified"
        ),
        "candidate": result,
        "usage": response.usage,
        "provider_requests": 1,
        "model": model,
        "content_sha256": evidence["content_sha256"],
        "availability_verified": False,
    }
