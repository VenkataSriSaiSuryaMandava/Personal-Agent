"""End-to-end signed TLS inference tests.

The actual Gemini HTTP transport is mocked. No external
provider requests, credentials or private records are used.
"""

import json
import sqlite3
import time

from unittest.mock import Mock

import pytest

from aegis.distributed import dynamic_inference as dynamic
from aegis.distributed import inference_rpc as rpc
from aegis.distributed.inference_contract import issue
from aegis.models.registry import GEMINI_MODEL

from aegis.security.gateway import (
    GatewayDenied,
    ProviderUnavailable,
)

from aegis.security.rate_limit import RateLimitExceeded
from aegis.services import candidate_ai

from test_distributed_inference import service, KEY


@pytest.fixture
def endpoint(service, monkeypatch):
    monkeypatch.setattr(
        dynamic,
        "DYNAMIC_URL",
        rpc.URL + "/reviewed",
    )

    return service


def provider_response(provider, text, structured=False):
    candidate = {
        "content": {
            "parts": [{"text": text}],
        },
    }

    if structured:
        candidate["finishReason"] = "STOP"

    provider._opener.open.return_value.__enter__.return_value.read.return_value = json.dumps({
        "candidates": [candidate],
        "usageMetadata": {
            "promptTokenCount": 20,
            "candidatesTokenCount": 10,
            "totalTokenCount": 30,
        },
    }).encode()


def conversation():
    return dynamic.remote_reviewed(
        "reviewed_conversation",
        "synthetic",
        GEMINI_MODEL,
        "Synthetic reviewed engineering question",
        recheck=lambda: None,
    )


def test_reviewed_conversation_over_tls(endpoint):
    provider, _, guard, _ = endpoint

    provider_response(
        provider, "Synthetic answer",
    )

    result = conversation()

    assert result.text == "Synthetic answer"
    assert result.usage["total_tokens"] == 30

    provider._opener.open.assert_called_once()

    with sqlite3.connect(guard.path) as db:
        assert db.execute(
            "SELECT status,total_tokens FROM dispatch_usage"
        ).fetchall() == [("completed", 30)]


def test_public_job_over_tls(endpoint):
    provider, _, _, _ = endpoint

    from aegis.services.public_job_intelligence import (
        RESPONSE_SCHEMA,
        INSTRUCTIONS,
    )

    provider_response(
        provider,
        '{"sections":[{"category":"other","lines":[1]}]}',
        structured=True,
    )

    result = dynamic.remote_reviewed(
        "public_job_analysis",
        "public",
        GEMINI_MODEL,
        '{"1":"Synthetic public job evidence"}',
        recheck=lambda: None,
    )

    assert json.loads(result.text)["sections"]

    request = provider._opener.open.call_args.args[0]
    payload = json.loads(request.data)

    assert payload["generationConfig"]["responseSchema"] == RESPONSE_SCHEMA
    assert payload["systemInstruction"]["parts"][0]["text"] == INSTRUCTIONS


def test_candidate_over_tls(endpoint):
    provider, _, _, _ = endpoint

    provider_response(
        provider,
        '{"items":[{"requirement":"Python required",'
        '"evidence":"Python experience","status":"matched"}]}',
        structured=True,
    )

    prompt = candidate_ai.canonical({
        "resume": "Python experience",
        "job_description": "Python required",
    })

    consent = Mock()

    result = dynamic.remote_reviewed(
        candidate_ai.PURPOSE,
        "personal",
        GEMINI_MODEL,
        prompt,
        recheck=lambda: None,
        dispatch_recheck=consent,
    )

    consent.assert_called_once()

    request = provider._opener.open.call_args.args[0]
    payload = json.loads(request.data)

    assert payload["contents"][0]["parts"][0]["text"] == prompt
    assert payload["generationConfig"]["responseSchema"] == candidate_ai.RESPONSE_SCHEMA
    assert result.usage["total_tokens"] == 30


def test_revoked_consent_before_provider_dispatch(endpoint):
    provider, _, guard, _ = endpoint

    def denied():
        raise GatewayDenied("Synthetic consent revoked")

    with pytest.raises(GatewayDenied):
        dynamic.remote_reviewed(
            candidate_ai.PURPOSE,
            "personal",
            GEMINI_MODEL,
            candidate_ai.canonical({
                "resume": "Synthetic resume",
                "job_description": "Synthetic job",
            }),
            recheck=lambda: None,
            dispatch_recheck=denied,
        )

    provider._opener.open.assert_not_called()

    with sqlite3.connect(guard.path) as db:
        assert db.execute(
            "SELECT status FROM dispatch_usage"
        ).fetchall() == [("denied",)]


def test_stop_after_reservation(endpoint, monkeypatch):
    provider, enabled, guard, _ = endpoint

    reserve = guard.reserve

    def stop(claims):
        reserve(claims)
        enabled.side_effect = GatewayDenied("Stopped")

    monkeypatch.setattr(guard, "reserve", stop)

    with pytest.raises(GatewayDenied):
        conversation()

    provider._opener.open.assert_not_called()


def test_dynamic_quota_enforced(endpoint):
    provider, _, _, _ = endpoint

    provider_response(
        provider, "Synthetic answer",
    )

    for _ in range(3):
        conversation()

    with pytest.raises(RateLimitExceeded):
        conversation()

    assert provider._opener.open.call_count == 3


def test_provider_failure_not_retried(endpoint):
    provider, _, guard, _ = endpoint

    import urllib.error

    provider._opener.open.side_effect = urllib.error.HTTPError(
        "https://example.invalid",
        503,
        "Synthetic provider unavailable",
        {},
        None,
    )

    with pytest.raises(ProviderUnavailable):
        conversation()

    assert provider._opener.open.call_count == 1

    with sqlite3.connect(guard.path) as db:
        assert db.execute(
            "SELECT status,total_tokens FROM dispatch_usage"
        ).fetchall() == [("uncertain", None)]


def test_unusable_response_retains_usage(endpoint):
    provider, _, guard, _ = endpoint

    provider._opener.open.return_value.__enter__.return_value.read.return_value = json.dumps({
        "usageMetadata": {"totalTokenCount": 25},
    }).encode()

    with pytest.raises(ProviderUnavailable):
        conversation()

    assert provider._opener.open.call_count == 1

    with sqlite3.connect(guard.path) as db:
        assert db.execute(
            "SELECT status,total_tokens FROM dispatch_usage"
        ).fetchall() == [("uncertain", 25)]


def test_dynamic_replay_denied_after_first_dispatch(
    endpoint,
):
    import ssl
    import urllib.request
    import urllib.error

    provider, _, _, cert = endpoint

    provider_response(
        provider, "Synthetic answer",
    )

    envelope = issue(
        KEY,
        purpose="reviewed_conversation",
        classification="synthetic",
        model=GEMINI_MODEL,
        payload={"prompt": "Synthetic reviewed question"},
    )

    def send():
        request = urllib.request.Request(
            dynamic.DYNAMIC_URL,
            data=rpc.canonical(envelope),
            headers={
                "Content-Type": "application/json",
            },
        )

        with urllib.request.urlopen(
            request,
            context=ssl.create_default_context(
                cafile=str(cert),
            ),
            timeout=5,
        ) as response:
            return json.load(response)

    with rpc.pending(
        KEY, envelope, lambda: None,
    ):
        assert send()["message"] == "Synthetic answer"

    with pytest.raises(urllib.error.HTTPError) as error:
        send()

    assert error.value.code == 403
    error.value.close()

    assert provider._opener.open.call_count == 1
