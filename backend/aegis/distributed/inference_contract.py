"""Signed, purpose-bound dynamic inference contracts.

Contract validation does not grant permission to transmit data.
The Owner service must independently authorize the exact reviewed
content and revalidate authorization before provider dispatch.
"""

import hashlib
import hmac
import json
import re
import secrets
import time

from aegis.distributed.inference_rpc import canonical
from aegis.models.registry import resolve_model
from aegis.security.gateway import GatewayDenied


VERSION = 2
OPERATION = "reviewed.inference.v2"

MAX_PROMPT_BYTES = 65536

from aegis.distributed.gemini_review import EXAMPLES, PROBE, NOTES

PURPOSES = {
    PROBE: frozenset({"synthetic"}),
    NOTES: frozenset({"synthetic"}),
    "reviewed_conversation": frozenset({
        "public", "synthetic",
    }),
    "public_job_analysis": frozenset({
        "public",
    }),
    "public_job_search_v1": frozenset({
        "public",
    }),
    "public_job_extraction_v1": frozenset({
        "public",
    }),
    "candidate_match_v1": frozenset({
        "personal",
    }),
}

CLAIM_FIELDS = frozenset({
    "version",
    "issuer",
    "audience",
    "operation",
    "purpose",
    "classification",
    "model",
    "issued",
    "expires",
    "nonce",
    "payload_digest",
})


def validate_payload(purpose, classification, payload):
    if type(purpose) is not str or purpose not in PURPOSES:
        raise GatewayDenied("Inference purpose denied")

    if (
        type(classification) is not str
        or classification not in PURPOSES[purpose]
    ):
        raise GatewayDenied("Data classification denied")

    if type(payload) is not dict or set(payload) != {"prompt"}:
        raise GatewayDenied("Invalid inference payload")

    prompt = payload["prompt"]

    if type(prompt) is not str or not prompt.strip():
        raise GatewayDenied("Invalid inference prompt")

    try:
        size = len(prompt.encode("utf-8"))
    except UnicodeError:
        raise GatewayDenied("Invalid inference encoding") from None

    if purpose == PROBE and not re.fullmatch("[a-f0-9]{32}", prompt):
        raise GatewayDenied("Invalid synthetic check")
    if purpose == NOTES and prompt not in EXAMPLES:
        raise GatewayDenied("Only synthetic example identifiers accepted")

    if purpose == "public_job_extraction_v1":
        from aegis.services.ai_job_extraction import validate_prompt

        validate_prompt(prompt)

    elif purpose == "public_job_search_v1":
        from aegis.services.job_search_queries import validate_query

        try:
            validate_query(prompt)
        except (ValueError, TypeError):
            raise GatewayDenied(
                "Unreviewed search query"
            ) from None

    elif purpose == "candidate_match_v1":
        from aegis.models.gemini import unique_fields
        from aegis.services.candidate_ai import (
            check_content,
            canonical as candidate_canonical,
            MAX_INPUT_BYTES,
        )

        if not 0 < size <= MAX_INPUT_BYTES:
            raise GatewayDenied("Candidate payload exceeds limit")

        try:
            selected = json.loads(
                prompt,
                object_pairs_hook=unique_fields,
            )

            if type(selected) is not dict or set(selected) != {
                "resume", "job_description",
            }:
                raise ValueError()

            if any(
                type(value) is not str or not value.strip()
                for value in selected.values()
            ):
                raise ValueError()

            if candidate_canonical(selected) != prompt:
                raise ValueError()

            check_content(selected["resume"])
            check_content(selected["job_description"])

        except (
            ValueError, TypeError, RecursionError,
            GatewayDenied,
        ):
            raise GatewayDenied(
                "Candidate payload denied"
            ) from None

    elif not 0 < size <= MAX_PROMPT_BYTES:
        raise GatewayDenied("Inference payload exceeds limit")

    return payload


def digest_payload(payload):
    return hashlib.sha256(canonical(payload)).hexdigest()


def validate_route(purpose, classification, model, provider):
    if purpose in (PROBE, NOTES):
        from aegis.models.registry import GEMINI_MODEL

        if provider is not None or model != GEMINI_MODEL:
            raise GatewayDenied("Synthetic Gemini requests cannot change providers or models")
    if type(model) is not str:
        raise GatewayDenied("Inference model denied")
    if provider is None:
        if resolve_model(requested_model=model) != model:
            raise GatewayDenied("Inference model denied")
        return
    if type(provider) is not str or purpose != "reviewed_conversation":
        raise GatewayDenied("Provider selection denied")
    from aegis.models.openai_compatible import reviewed_route
    from aegis.policy import DataClass

    reviewed_route(provider, model, DataClass(classification))


def issue(
    key,
    *,
    purpose,
    classification,
    model,
    payload,
    provider=None,
    now=None,
):
    if type(key) is not bytes or len(key) != 32:
        raise GatewayDenied("Invalid inference signing key")

    validate_payload(purpose, classification, payload)

    validate_route(purpose, classification, model, provider)

    now = int(time.time()) if now is None else now

    if type(now) is not int or now < 0:
        raise GatewayDenied("Invalid inference timestamp")

    claims = {
        "version": VERSION,
        "issuer": "owner-backend",
        "audience": "ai-gateway",
        "operation": OPERATION,
        "purpose": purpose,
        "classification": classification,
        "model": model,
        "issued": now,
        "expires": now + 30,
        "nonce": secrets.token_hex(16),
        "payload_digest": digest_payload(payload),
    }

    if provider is not None:
        claims["provider"] = provider

    signature = hmac.new(
        key,
        canonical(claims),
        hashlib.sha256,
    ).hexdigest()

    return {
        "claims": claims,
        "signature": signature,
        "payload": dict(payload),
    }


def verify(key, envelope, *, now=None):
    """Verify integrity, scope and expiry.

    Persistent replay protection and live authorization are
    mandatory separate steps before provider dispatch.
    """

    now = int(time.time()) if now is None else now

    try:
        if type(key) is not bytes or len(key) != 32:
            raise ValueError()

        if type(now) is not int or now < 0:
            raise ValueError()

        if type(envelope) is not dict or set(envelope) != {
            "claims", "signature", "payload",
        }:
            raise ValueError()

        claims = envelope["claims"]
        signature = envelope["signature"]
        payload = envelope["payload"]

        if type(claims) is not dict or set(claims) not in (CLAIM_FIELDS, CLAIM_FIELDS | {"provider"}):
            raise ValueError()

        if type(signature) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", signature,
        ):
            raise ValueError()

        if (
            type(claims["version"]) is not int
            or claims["version"] != VERSION
            or claims["issuer"] != "owner-backend"
            or claims["audience"] != "ai-gateway"
            or claims["operation"] != OPERATION
        ):
            raise ValueError()

        issued = claims["issued"]
        expires = claims["expires"]

        if (
            type(issued) is not int
            or type(expires) is not int
            or not 0 <= issued <= now < expires <= issued + 30
        ):
            raise ValueError()

        nonce = claims["nonce"]

        if type(nonce) is not str or not re.fullmatch(
            r"[0-9a-f]{32}", nonce,
        ):
            raise ValueError()

        digest = claims["payload_digest"]

        if type(digest) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", digest,
        ):
            raise ValueError()

        validate_payload(
            claims["purpose"], claims["classification"], payload,
        )
        if "provider" in claims and claims["provider"] is None:
            raise ValueError()
        validate_route(claims["purpose"], claims["classification"], claims["model"], claims.get("provider"))

        expected = hmac.new(
            key,
            canonical(claims),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(signature, expected):
            raise ValueError()

        if not hmac.compare_digest(
            digest, digest_payload(payload),
        ):
            raise ValueError()

        return dict(claims), dict(payload)

    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
        GatewayDenied,
    ):
        raise GatewayDenied(
            "Dynamic inference contract denied"
        ) from None
