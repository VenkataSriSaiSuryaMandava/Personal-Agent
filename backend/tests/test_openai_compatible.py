import io
import json

import pytest

from aegis.models import openai_compatible as adapters
from aegis.policy import DataClass
from aegis.security.gateway import GatewayDenied, ProviderQuotaExceeded, ProviderUnavailable


@pytest.mark.parametrize("provider", tuple(adapters.ENDPOINTS))
def test_chat_wire_contract(provider, monkeypatch):
    model = "test/model:free" if provider == "openrouter" else "test-model"
    route = adapters.ReviewedRoute(provider, model, "test-upstream", "test-account", frozenset({DataClass.SYNTHETIC}))
    with pytest.raises(GatewayDenied):
        adapters.OpenAICompatibleProvider(route, "synthetic-key")
    monkeypatch.setattr(adapters, "APPROVED_ROUTES", (route,))
    effects = []

    def send(request, timeout):
        assert effects == ["authorized"]
        assert request.full_url == adapters.ENDPOINTS[provider]
        assert request.get_header("Authorization") == "Bearer synthetic-key"
        assert timeout == 20
        body = json.loads(request.data)
        assert body["model"] == model
        assert body["messages"] == [{"role": "user", "content": "Synthetic prompt"}]
        assert not body["stream"]
        if provider == "openrouter":
            assert body["provider"] == {
                "only": ["test-upstream"], "allow_fallbacks": False,
                "data_collection": "deny", "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
        return io.BytesIO(json.dumps({
            "model": model,
            "choices": [{"finish_reason": "stop", "message": {"content": "Synthetic result"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        }).encode())

    adapter = adapters.OpenAICompatibleProvider(route, "synthetic-key", open_request=send)
    with pytest.raises(GatewayDenied):
        adapter.complete("Synthetic prompt", classification=DataClass.PERSONAL, before_send=lambda: pytest.fail())
    assert adapter.complete("Synthetic prompt", classification=DataClass.SYNTHETIC,
                            before_send=lambda: effects.append("authorized")) == "Synthetic result"
    assert adapter.usage == {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}


def test_fallback_skips_shared_quota_and_aborts_on_uncertainty(monkeypatch):
    allowed = frozenset({DataClass.SYNTHETIC})
    direct = adapters.ReviewedRoute("groq", "model", "groq", "scope-one", allowed)
    same_upstream = adapters.ReviewedRoute("omniroute", "model", "groq", "scope-one", allowed)
    separate = adapters.ReviewedRoute("freellmapi", "model", "other", "scope-two", allowed)
    routes = (direct, same_upstream, separate)
    monkeypatch.setattr(adapters, "APPROVED_ROUTES", routes)
    calls = []

    def dispatch(route, *_):
        calls.append(route)
        if route == direct:
            raise ProviderQuotaExceeded()
        return "Synthetic result"

    assert adapters.complete_reviewed_routes(
        routes, "test", DataClass.SYNTHETIC, lambda _: True, dispatch
    ) == "Synthetic result"
    assert calls == [direct, separate]

    def uncertain(route, *_):
        assert route == direct
        raise ProviderUnavailable("Uncertain dispatch")

    with pytest.raises(ProviderUnavailable, match="Uncertain"):
        adapters.complete_reviewed_routes(routes, "test", DataClass.SYNTHETIC, lambda _: True, uncertain)
