"""Signed Owner operations with a closed synthetic vocabulary."""
from aegis.distributed.dynamic_inference import remote_reviewed
from aegis.distributed.gemini_review import NOTES, PROBE, EXAMPLES
from aegis.models.registry import GEMINI_MODEL, resolve_model
from aegis.security.gateway import GatewayDenied, ProviderUnavailable, ProviderQuotaExceeded
from aegis.security.rate_limit import RateLimitExceeded
from aegis.services.conversation import check_enabled


def cloud_ready():
    try:
        check_enabled()
        return resolve_model() == GEMINI_MODEL
    except GatewayDenied:
        return False


def dispatch(purpose, code, recheck):
    version = check_enabled()
    if resolve_model() != GEMINI_MODEL:
        raise GatewayDenied("Gemini model mismatch")

    def current():
        recheck()
        if check_enabled() != version or resolve_model() != GEMINI_MODEL:
            raise GatewayDenied("Owner policy changed")

    result = remote_reviewed(purpose, "synthetic", GEMINI_MODEL, code, recheck=current)
    current()
    return result.text.strip()


def validate_connection(operation, recheck, manage):
    staged = manage(operation, recheck)
    recheck()
    if not staged.get("reviewed"):
        return {"failure": "review"}
    try:
        check_enabled()
    except GatewayDenied:
        return {"failure": "controls"}
    try:
        result = dispatch(PROBE, staged["attempt"], recheck)
    except (ProviderQuotaExceeded, RateLimitExceeded):
        return {"failure": "quota"}
    except GatewayDenied:
        return {"failure": "denied"}
    except ProviderUnavailable:
        return {"failure": "provider"}
    return {"ok": True} if result == "OK" else {"failure": "response"}


def interpret(code, recheck):
    if code not in EXAMPLES:
        raise GatewayDenied("Unknown example")
    label = dispatch(NOTES, code, recheck).upper()
    if label not in {"CREATED", "EVENT", "REJECTION", "TASK", "INTERVIEW"}:
        raise GatewayDenied("Unrecognized intent")
    return label
