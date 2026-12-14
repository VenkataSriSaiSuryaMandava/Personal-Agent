import io
import json

import pytest

from aegis.models.gemini import GeminiProvider
from aegis.services.job_search_queries import build_queries
from aegis.services import grounded_job_search as search

from aegis.distributed.inference_contract import validate_payload
from aegis.security.gateway import (
    GatewayContext,
    GatewayDenied,
    OutboundGateway,
)


QUERY = build_queries([
    "Software Engineer"
])["queries"][0]["query"]


def provider_data():
    return {
        "candidates": [{
            "finishReason": "STOP",
            "groundingMetadata": {
                "webSearchQueries": [
                    "synthetic job search",
                ],
                "groundingChunks": [
                    {
                        "web": {
                            "uri": "https://jobs.lever.co/synthetic",
                            "title": "Synthetic job source",
                        },
                    },
                ],
            },
        }],
        "usageMetadata": {
            "promptTokenCount": 20,
            "candidatesTokenCount": 30,
            "totalTokenCount": 50,
        },
    }


def test_grounding_metadata_only():
    data = provider_data()

    data["candidates"][0]["content"] = {
        "parts": [{
            "text": "https://invented.example/job",
        }],
    }

    result = search.normalize_grounding(data)

    assert len(result["references"]) == 1

    assert result["references"][0]["url"] == (
        "https://jobs.lever.co/synthetic"
    )

    assert result["verified_jobs"] == 0
    assert result["availability_verified"] is False


def test_missing_grounding_denied():
    with pytest.raises(ValueError):
        search.normalize_grounding({
            "candidates": [{
                "finishReason": "STOP",
            }],
        })


def test_duplicate_and_unsafe_references():
    data = provider_data()

    chunks = data["candidates"][0][
        "groundingMetadata"
    ]["groundingChunks"]

    chunks.append(chunks[0])

    chunks.append({
        "web": {
            "uri": "https://127.0.0.1/private",
            "title": "Private destination",
        },
    })

    result = search.normalize_grounding(data)

    assert len(result["references"]) == 1


def test_reviewed_query_contract():
    assert validate_payload(
        "public_job_search_v1",
        "public",
        {"prompt": QUERY},
    ) == {"prompt": QUERY}


@pytest.mark.parametrize("classification,query", [
    ("personal", QUERY),
    ("public", "Send private resume records"),
    ("public", "synthetic@example.invalid"),
])
def test_invalid_search_contract(
    classification, query,
):
    with pytest.raises(GatewayDenied):
        validate_payload(
            "public_job_search_v1",
            classification,
            {"prompt": query},
        )


def test_result_round_trip():
    result = search.normalize_grounding(
        provider_data(),
    )

    assert search.decode_result(
        json.dumps(result)
    ) == result


def test_unverified_job_claim_rejected():
    result = search.normalize_grounding(
        provider_data(),
    )

    result["verified_jobs"] = 1

    with pytest.raises(ValueError):
        search.decode_result(json.dumps(result))


def test_disabled_search(monkeypatch):
    monkeypatch.delenv(
        "AEGIS_GROUNDED_SEARCH",
        raising=False,
    )

    gateway = OutboundGateway(
        object(),
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
        ),
    )

    with pytest.raises(GatewayDenied):
        gateway.complete_grounded_search(QUERY)


def test_mocked_grounded_provider(monkeypatch):
    monkeypatch.setenv(
        "AEGIS_GROUNDED_SEARCH", "1",
    )

    monkeypatch.setattr(
        "aegis.models.gemini.ai_enabled",
        lambda: True,
    )

    provider = GeminiProvider(
        "synthetic-test-key",
        "gemini-3.1-flash-lite",
    )

    checks = []

    provider.before_send = (
        lambda: checks.append(True)
    )

    class FakeOpener:
        def open(self, request, timeout):
            assert checks == [True]

            payload = json.loads(
                request.data,
            )

            assert payload["tools"] == [
                {"google_search": {}}
            ]

            assert payload["contents"][0][
                "parts"
            ][0]["text"] == QUERY

            assert timeout == 30

            return io.BytesIO(
                json.dumps(provider_data()).encode()
            )

    provider._opener = FakeOpener()

    response = provider.complete_grounded_search(
        QUERY,
    )

    assert response.usage["total_tokens"] == 50

    result = search.decode_result(
        response.text,
    )

    assert len(result["references"]) == 1


def test_no_automatic_retry(
    monkeypatch,
):
    monkeypatch.setenv(
        "AEGIS_GROUNDED_SEARCH", "1",
    )

    monkeypatch.setattr(
        "aegis.security.gateway.ai_enabled",
        lambda: True,
    )

    from aegis.security.gateway import ProviderUnavailable

    calls = []

    class Provider:
        before_send = staticmethod(lambda: None)

        def complete_grounded_search(self, query):
            calls.append(query)
            raise OSError("Synthetic provider failure")

    gateway = OutboundGateway(
        Provider(),
        GatewayContext(
            cloud_enabled=True,
            scoped_grant=True,
        ),
        before_request=lambda: None,
    )

    with pytest.raises(ProviderUnavailable):
        gateway.complete_grounded_search(QUERY)

    assert calls == [QUERY]
