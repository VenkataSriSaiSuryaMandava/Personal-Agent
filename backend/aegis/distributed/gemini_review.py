"""Gateway-only, purpose-limited routes. No approval evidence in source control."""
import json
import os
import re
import stat
import time
from pathlib import Path

from aegis.models.openai_compatible import ReviewedRoute
from aegis.models.registry import GEMINI_MODEL
from aegis.policy import DataClass
from aegis.security.gateway import GatewayDenied
from aegis.security.rate_limit import (
    GEMINI_RPM,
    GEMINI_RPD,
    GEMINI_MAX_PROMPT_BYTES,
)

PROBE = "gemini_check_v1"
NOTES = "notes_intent_v1"
SCOPE = "public-synthetic-v1"
REVIEW_TTL_SECONDS = 86400
# Only these complete, pre-reviewed examples can reach the provider.
EXAMPLES = {
    "history": "Which date refers to creation? I told you on Monday about an event on Friday.",
    "agenda": "Which date refers to an event? I told you on Monday about a meeting on Friday.",
    "career": "An example employer decided not to proceed. Classify the outcome.",
    "task": "I must complete an example errand. Classify this statement.",
    "interview": "I have a screening call for a role. Classify this example.",
}
PROBE_TEXT = "Return exactly OK for this synthetic connectivity test."


def template(code):
    if code not in EXAMPLES:
        raise GatewayDenied("Unknown synthetic example")
    return "Reply with one label only: CREATED, EVENT, REJECTION, TASK, INTERVIEW. " + EXAMPLES[code]


def reviewed(vault, revision, now=None):
    """The operator records a recent, private, revision-bound billing review."""
    now = int(time.time()) if now is None else now
    path = Path(vault.path).with_name("gemini-review.json")
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > 1024):
                return None
            from aegis.models.gemini import unique_fields
            evidence = json.loads(stream.read(1025),object_pairs_hook=unique_fields)
        stamp = evidence["reviewed"]
        if (type(stamp) is not int or not stamp <= now < stamp + REVIEW_TTL_SECONDS or
                evidence != dict(reviewed=stamp, revision=revision, model=GEMINI_MODEL,
                                 billing="unlinked", tier="free", scope=SCOPE, spending="0")):
            return None
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        return None
    # Both operations share the Gemini ledger, even across credential rotation.
    # Gemini routes share a persistent limit of 15 RPM and 500
    # requests per rolling 24 hours.
    # Synthetic templates are limited to 256 ASCII bytes.
    # Reviewed conversations have a separate prompt-size limit.
    # Aggregate token enforcement is not yet implemented.
    return ReviewedRoute("gemini", GEMINI_MODEL, "gemini", "gemini",
                         frozenset({DataClass.PUBLIC, DataClass.SYNTHETIC}),
                         GEMINI_RPM, GEMINI_RPD, revision)


def authorize(vault, purpose, model, classification, payload):
    if model != GEMINI_MODEL or classification is not DataClass.SYNTHETIC:
        raise GatewayDenied("Synthetic Gemini route only")
    probe = purpose == PROBE
    if probe:
        if not re.fullmatch("[a-f0-9]{32}", payload):
            raise GatewayDenied("Invalid validation attempt")
        prompt = PROBE_TEXT
    else:
        if purpose != NOTES:
            raise GatewayDenied("Unapproved Gemini purpose")
        prompt = template(payload)
    revision, key = vault.reviewed_credential(payload if probe else None)
    route = reviewed(vault, revision)
    if not route or not prompt.isascii() or len(prompt) > 256:
        raise GatewayDenied("Free-only account review missing or expired")
    return route, key, prompt


def authorize_conversation(
    vault, model, classification, prompt,
):
    """Authorize a bounded, explicitly reviewed Gemini conversation."""

    if model != GEMINI_MODEL:
        raise GatewayDenied("Gemini model denied")

    if classification not in (
        DataClass.PUBLIC, DataClass.SYNTHETIC,
    ):
        raise GatewayDenied("Private cloud content denied")

    if not isinstance(prompt, str) or not prompt.strip():
        raise GatewayDenied("Invalid conversation prompt")

    # Preserve the conservative free-tier input budget.
    if len(prompt.encode("utf-8")) > GEMINI_MAX_PROMPT_BYTES:
        raise GatewayDenied("Conversation context exceeds budget")

    revision, key = vault.reviewed_credential()

    route = reviewed(vault, revision)

    if route is None:
        raise GatewayDenied("Free-tier review missing or expired")

    if classification not in route.allowed_data:
        raise GatewayDenied("Conversation classification not approved")

    route = ReviewedRoute(
        provider=route.provider,
        model=route.model,
        upstream=route.upstream,
        quota_group=route.quota_group,
        allowed_data=frozenset({
            DataClass.PUBLIC,
            DataClass.SYNTHETIC,
        }),
        per_minute=route.per_minute,
        per_day=route.per_day,
        credential_revision=revision,
    )

    return route, key, prompt
