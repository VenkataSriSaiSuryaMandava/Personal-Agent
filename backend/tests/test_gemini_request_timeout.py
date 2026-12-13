import io
import json
from unittest.mock import Mock

from aegis.models.gemini import GeminiProvider


def test_request_timeouts_for_standard_and_structured(monkeypatch):
    monkeypatch.setenv("AEGIS_AI_ENABLED", "1")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    provider = GeminiProvider("synthetic-test-value", "gemini-3.1-flash-lite")
    response = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"status":"OK"}'}]}}]}
    opener = Mock()
    opener.open.side_effect = [io.BytesIO(json.dumps(response).encode()), io.BytesIO(json.dumps(response).encode())]
    provider._opener = opener
    assert provider.complete("Synthetic") == '{"status":"OK"}'
    assert provider.complete_structured("Synthetic", {"type": "OBJECT"}, "Synthetic").text == '{"status":"OK"}'
    assert [call.kwargs["timeout"] for call in opener.open.call_args_list] == [20, 30]
