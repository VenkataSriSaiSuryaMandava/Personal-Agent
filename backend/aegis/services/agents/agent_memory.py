"""Local memory retrieval for registered agent operations.

Private content is never included in persistent workflow
outputs or automatically transmitted to an AI provider.
"""

import os

from aegis.services.agents.internal_memory import recall
from aegis.services.agents.permissions import CapabilityDenied
from aegis.storage.settings import load_settings
from aegis.security.gateway import ProviderUnavailable


ALLOWED_CAPABILITIES = frozenset({
    "career.company_summary",
})


def owner_runtime():
    return (
        os.getenv("AEGIS_RUNTIME_MODE") == "private"
        and os.getenv("AEGIS_PUBLIC_DEMO", "0") == "0"
        and os.getenv("AEGIS_DEMO_MODE", "0") == "0"
    )


def prepare_company_context(
    user_id,
    company,
    path,
    *,
    reauthorize,
):
    if type(user_id) is not int or user_id != 1:
        raise CapabilityDenied("Owner required")

    if not owner_runtime():
        raise CapabilityDenied("Owner required")

    if (
        type(company) is not str
        or not company.strip()
        or len(company) > 160
    ):
        raise ValueError("Invalid company context")

    reauthorize()

    before = load_settings(path)

    if before.settings.emergency_stop:
        raise CapabilityDenied("Emergency stop active")

    result = recall(
        user_id,
        company,
        limit=4,
        path=path,
    )

    reauthorize()

    after = load_settings(path)

    if (
        after.revision != before.revision
        or after.settings.emergency_stop
        or not owner_runtime()
    ):
        raise CapabilityDenied("Memory permission changed")

    return result


def summarize_context(result):
    """Only bounded processing metadata may be persisted."""

    matches = result["matches"]

    return {
        "status": "prepared",
        "matches": len(matches),
        "input_bytes": result["input_bytes"],
        "serialized_bytes": result["serialized_bytes"],
        "local_only": True,
    }


def company_memory_metrics(
    user_id,
    company,
    path,
    *,
    reauthorize,
):
    if not owner_runtime():
        return None

    try:
        result = prepare_company_context(
            user_id,
            company,
            path,
            reauthorize=reauthorize,
        )

        return summarize_context(result)

    except ProviderUnavailable:
        # Memory unavailability must not cause fallback
        # to a cloud provider or unverified memory data.
        return {
            "status": "unavailable",
            "matches": 0,
            "input_bytes": 0,
            "serialized_bytes": 0,
            "local_only": True,
        }
