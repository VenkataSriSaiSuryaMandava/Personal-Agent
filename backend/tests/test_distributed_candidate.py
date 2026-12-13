"""Synthetic candidate inference contracts. No live provider calls."""

import json
from types import SimpleNamespace

import pytest

from aegis.distributed.inference_contract import (
    issue,
    verify,
    validate_payload,
)
from aegis.models.registry import resolve_model
from aegis.models.gemini import StructuredResponse
from aegis.security.gateway import (
    GatewayContext,
    GatewayDenied,
    OutboundGateway,
)
from aegis.services import candidate_ai as candidate


KEY = b"x" * 32
NOW = 2000000000


def prompt():
    return candidate.canonical({
        "resume": "Synthetic Python engineering experience",
        "job_description": "Python engineering required",
    })


def contract():
    return issue(
        KEY,
        purpose=candidate.PURPOSE,
        classification="personal",
        model=resolve_model(),
        payload={"prompt": prompt()},
        now=NOW,
    )


def test_candidate_exact_payload():
    claims, payload = verify(
        KEY, contract(), now=NOW,
    )

    assert claims["purpose"] == candidate.PURPOSE
    assert claims["classification"] == "personal"
    assert payload["prompt"] == prompt()


def test_candidate_payload_tampering_denied():
    envelope = contract()

    envelope["payload"]["prompt"] += " "

    with pytest.raises(GatewayDenied):
        verify(KEY, envelope, now=NOW)


@pytest.mark.parametrize("value", [
    {"resume": "text"},
    {"resume": "", "job_description": "text"},
    {"resume": "text", "job_description": 123},
    {"resume": "text", "job_description": "text", "memory": "extra"},
    {"resume": "password: synthetic-secret", "job_description": "text"},
    {"resume": "x" * 100001, "job_description": "text"},
])
def test_invalid_candidate_payload(value):
    with pytest.raises(GatewayDenied):
        validate_payload(
            candidate.PURPOSE,
            "personal",
            {"prompt": candidate.canonical(value)},
        )


def test_candidate_cannot_use_public_classification():
    with pytest.raises(GatewayDenied):
        validate_payload(
            candidate.PURPOSE,
            "public",
            {"prompt": prompt()},
        )


def test_personal_data_cannot_use_conversation_contract():
    with pytest.raises(GatewayDenied):
        validate_payload(
            "reviewed_conversation",
            "personal",
            {"prompt": prompt()},
        )


def test_candidate_requires_live_dispatch():
    gateway = OutboundGateway(
        SimpleNamespace(before_send=None),
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
        ),
        before_request=lambda: None,
    )

    with pytest.raises(GatewayDenied):
        gateway.complete_dispatched_candidate(
            prompt(),
            confirm_consent=lambda: None,
        )


def test_candidate_requires_quota_reservation():
    confirm = lambda: None

    gateway = OutboundGateway(
        SimpleNamespace(before_send=confirm),
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
        ),
    )

    with pytest.raises(GatewayDenied):
        gateway.complete_dispatched_candidate(
            prompt(),
            confirm_consent=confirm,
        )


def test_structured_candidate_dispatch(monkeypatch):
    from aegis.security import gateway as gateway_module

    monkeypatch.setattr(
        gateway_module,
        "ai_enabled",
        lambda: True,
    )

    calls = []

    def confirm():
        calls.append("consent")

    def reserve():
        calls.append("reserve")

    class Provider:
        before_send = staticmethod(confirm)

        def complete_structured(
            self, text, schema, instructions,
        ):
            self.before_send()

            assert text == prompt()
            assert schema == candidate.RESPONSE_SCHEMA
            assert instructions == candidate.INSTRUCTIONS

            calls.append("provider")

            return StructuredResponse(
                '{"items":[]}',
                {"total_tokens": 10},
            )

    gateway = OutboundGateway(
        Provider(),
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
        ),
        before_request=reserve,
    )

    response = gateway.complete_dispatched_candidate(
        prompt(),
        confirm_consent=confirm,
    )

    assert response.usage == {"total_tokens": 10}
    assert calls == ["reserve", "consent", "provider"]


def test_stopped_candidate_gateway_denied():
    confirm = lambda: None

    gateway = OutboundGateway(
        SimpleNamespace(before_send=confirm),
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
            emergency_stop=True,
        ),
        before_request=lambda: None,
    )

    with pytest.raises(GatewayDenied):
        gateway.complete_dispatched_candidate(
            prompt(),
            confirm_consent=confirm,
        )


def test_candidate_terms_gate_stays_authoritative(monkeypatch):
    monkeypatch.setenv(
        "AEGIS_DISTRIBUTED_INFERENCE", "1",
    )

    monkeypatch.delenv(
        "AEGIS_CANDIDATE_GEMINI_TERMS_REVIEWED",
        raising=False,
    )

    with pytest.raises(GatewayDenied):
        candidate.execute(
            None, 1, "synthetic-session",
            "synthetic-challenge",
            "synthetic-digest",
            approved=True,
        )
