"""Synthetic signed inference contract tests."""

import copy
import hashlib
import hmac

import pytest

from aegis.distributed import inference_contract as contract
from aegis.distributed.inference_rpc import canonical
from aegis.models.registry import resolve_model
from aegis.security.gateway import GatewayDenied


KEY = b"x" * 32
NOW = 2000000000


def envelope(**overrides):
    params = {
        "purpose": "reviewed_conversation",
        "classification": "synthetic",
        "model": resolve_model(),
        "payload": {"prompt": "Synthetic reviewed question"},
        "now": NOW,
    }

    params.update(overrides)

    return contract.issue(KEY, **params)


def resign(value):
    value["signature"] = hmac.new(
        KEY,
        canonical(value["claims"]),
        hashlib.sha256,
    ).hexdigest()

    return value


def test_valid_reviewed_conversation():
    value = envelope()

    claims, payload = contract.verify(
        KEY, value, now=NOW,
    )

    assert claims["purpose"] == "reviewed_conversation"
    assert payload == value["payload"]


def test_valid_public_job_contract():
    value = envelope(
        purpose="public_job_analysis",
        classification="public",
    )

    claims, payload = contract.verify(
        KEY, value, now=NOW,
    )

    assert claims["classification"] == "public"


def test_exact_content_binding():
    value = envelope()

    value["payload"]["prompt"] += " changed"

    with pytest.raises(GatewayDenied):
        contract.verify(KEY, value, now=NOW)


def test_modified_claim_rejected():
    value = envelope()

    value["claims"]["classification"] = "public"

    with pytest.raises(GatewayDenied):
        contract.verify(KEY, value, now=NOW)


def test_wrong_key_rejected():
    with pytest.raises(GatewayDenied):
        contract.verify(
            b"y" * 32,
            envelope(),
            now=NOW,
        )


def test_expired_contract():
    with pytest.raises(GatewayDenied):
        contract.verify(
            KEY, envelope(), now=NOW + 30,
        )


def test_future_contract():
    with pytest.raises(GatewayDenied):
        contract.verify(
            KEY, envelope(), now=NOW - 1,
        )


def test_distinct_nonce():
    assert (
        envelope()["claims"]["nonce"]
        != envelope()["claims"]["nonce"]
    )


@pytest.mark.parametrize("classification", [
    "personal",
    "secret",
    "credential",
    "unknown",
    None,
])
def test_private_data_classifications_denied(classification):
    with pytest.raises(GatewayDenied):
        envelope(classification=classification)


@pytest.mark.parametrize("purpose", [
    "candidate_match",
    "arbitrary_prompt",
    "email_processing",
    "external_action",
    "unknown",
])
def test_unregistered_purpose_denied(purpose):
    with pytest.raises(GatewayDenied):
        envelope(purpose=purpose)


def test_public_job_requires_public_classification():
    with pytest.raises(GatewayDenied):
        envelope(
            purpose="public_job_analysis",
            classification="synthetic",
        )


@pytest.mark.parametrize("payload", [
    {},
    {"prompt": ""},
    {"prompt": "   "},
    {"prompt": 123},
    {"prompt": "valid", "schema": {}},
    {"prompt": "valid", "instructions": "override"},
    {"prompt": "x" * 65537},
    {"prompt": "é" * 32769},
])
def test_invalid_payload_denied(payload):
    with pytest.raises(GatewayDenied):
        envelope(payload=payload)


def test_utf8_byte_limit():
    value = envelope(
        payload={"prompt": "é" * 32768},
    )

    contract.verify(KEY, value, now=NOW)


@pytest.mark.parametrize("field,value", [
    ("version", True),
    ("version", 3),
    ("audience", "external-service"),
    ("issuer", "guest-backend"),
    ("operation", "arbitrary"),
    ("nonce", "invalid"),
    ("expires", NOW + 31),
    ("issued", True),
    ("classification", "personal"),
    ("purpose", "candidate_match"),
])
def test_signed_but_invalid_claim_denied(field, value):
    data = envelope()

    data["claims"][field] = value

    resign(data)

    with pytest.raises(GatewayDenied):
        contract.verify(KEY, data, now=NOW)


def test_unknown_envelope_field():
    value = envelope()

    value["approved"] = True

    with pytest.raises(GatewayDenied):
        contract.verify(KEY, value, now=NOW)


def test_invalid_signature_format():
    value = envelope()

    value["signature"] = "invalid"

    with pytest.raises(GatewayDenied):
        contract.verify(KEY, value, now=NOW)


def test_payload_digest_must_match():
    value = envelope()

    value["claims"]["payload_digest"] = "a" * 64

    resign(value)

    with pytest.raises(GatewayDenied):
        contract.verify(KEY, value, now=NOW)


def test_returned_payload_independent():
    value = envelope()

    original = copy.deepcopy(value)

    claims, payload = contract.verify(
        KEY, value, now=NOW,
    )

    payload["prompt"] = "changed"
    claims["nonce"] = "changed"

    assert value == original
