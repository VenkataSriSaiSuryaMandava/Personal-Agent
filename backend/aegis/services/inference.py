import os

from aegis.models.gemini import GeminiProvider
from aegis.models.registry import (
    ACTIVE_PROVIDER,
    GEMINI_MODEL,
    create_provider,
    resolve_model,
)

from aegis.schemas.inference import (
    InferenceRequest,
    InferenceResponse,
)

from aegis.security.access import limiter
from aegis.security.runtime_controls import runtime_controls

from aegis.security.gateway import (
    GatewayContext,
    GatewayDenied,
    OutboundGateway,
)


ALLOWED_MODEL = GEMINI_MODEL


def run_inference(
    request: InferenceRequest,
    requested_model: str | None = None,
    *, reauthorize=None,
) -> InferenceResponse:

    if os.getenv("AEGIS_CLOUD_ENABLED") != "1":
        raise GatewayDenied(
            "Cloud inference is disabled"
        )

    if os.getenv("AEGIS_EMERGENCY_STOP") == "1":
        raise GatewayDenied(
            "Emergency stop is active"
        )

    revision = runtime_controls.require_cloud()

    if request.approved is not True:
        raise GatewayDenied(
            "Explicit approval is required"
        )

    model = resolve_model(
        ACTIVE_PROVIDER,
        requested_model,
    )

    # The existing Owner API, persistent quota and emergency stop remain authoritative.
    if os.getenv("AEGIS_DISTRIBUTED_INFERENCE") == "1":
        from aegis.distributed.inference_rpc import remote_inference

        def recheck():
            if reauthorize is None:
                raise GatewayDenied("Owner session required")
            reauthorize()
            if runtime_controls.require_cloud() != revision:
                raise GatewayDenied("Cloud settings changed")

        recheck()
        limiter.acquire()
        recheck()
        result = remote_inference(request.prompt_id, model, recheck=recheck)
        recheck()
        return InferenceResponse(model=model, message=result)

    provider = create_provider(
        ACTIVE_PROVIDER,
        model,
        factory=GeminiProvider,
    )

    def check_revision():
        if runtime_controls.require_cloud() != revision:
            raise GatewayDenied("Cloud settings changed")

    provider.before_send = check_revision

    def reserve_request():
        check_revision()
        limiter.acquire()
        check_revision()

    gateway = OutboundGateway(
        provider,
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
            emergency_stop=False,
        ),
        before_request=reserve_request,
    )

    result = gateway.complete(
        request.prompt_id
    )

    check_revision()

    return InferenceResponse(
        model=model,
        message=result,
    )
