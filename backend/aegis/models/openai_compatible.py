"""Bounded chat completion adapter for individually reviewed zero-cost routes."""

from dataclasses import dataclass
import json
import re
import urllib.error
import urllib.request
from types import MappingProxyType

from aegis.models.gemini import RejectRedirects, unique_fields
from aegis.policy import DataClass
from aegis.security.gateway import GatewayDenied, ProviderQuotaExceeded, ProviderUnavailable

ENDPOINTS = MappingProxyType({
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "omniroute": "http://127.0.0.1:20128/v1/chat/completions",
    "freellmapi": "http://127.0.0.1:20129/v1/chat/completions",
})


@dataclass(frozen=True)
class ReviewedRoute:
    """Operator-controlled evidence, never taken from credential configuration."""

    provider: str
    model: str
    upstream: str
    quota_group: str
    allowed_data: frozenset[DataClass]
    per_minute: int = 3
    per_day: int = 30
    credential_revision: str | None = None


# Until account, upstream and privacy reviews are complete there is no valid route.
APPROVED_ROUTES: tuple[ReviewedRoute, ...] = ()


def reviewed_route(provider, model, classification):
    routes = [
        route for route in APPROVED_ROUTES
        if route.provider == provider and route.model == model
        and classification in route.allowed_data
    ]
    if len(routes) != 1:
        raise GatewayDenied("No uniquely approved free-only route")
    return routes[0]


class OpenAICompatibleProvider:
    def __init__(self, route, api_key, *, open_request=None):
        if route.provider not in ENDPOINTS or route not in APPROVED_ROUTES:
            raise GatewayDenied("Provider route lacks a free-only review")
        if not route.upstream or not route.quota_group or not re.fullmatch(r"[a-zA-Z0-9_./:-]{1,128}", route.model):
            raise GatewayDenied("Invalid approved route")
        if route.provider == "openrouter" and not route.model.endswith(":free"):
            raise GatewayDenied("OpenRouter free variant required")
        if not api_key or not all(33 <= ord(c) <= 126 for c in api_key):
            raise ProviderUnavailable("Provider credential unavailable")
        self.route = route
        self._key = api_key
        self._open = open_request or urllib.request.build_opener(
            urllib.request.ProxyHandler({}), RejectRedirects()
        ).open
        self.usage = {}

    def complete(self, prompt, *, classification, before_send):
        self.usage = {}
        if classification not in self.route.allowed_data:
            raise GatewayDenied("Provider disclosure is outside approved scope")
        if not isinstance(prompt, str) or not 0 < len(prompt.encode()) <= 32000:
            raise GatewayDenied("Invalid provider input")
        body = {
            "model": self.route.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_completion_tokens": 1024,
            "stream": False,
        }
        if self.route.provider == "openrouter":
            body["provider"] = {
                "only": [self.route.upstream],
                "allow_fallbacks": False,
                "data_collection": "deny",
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
        request = urllib.request.Request(
            ENDPOINTS[self.route.provider], data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
        )
        before_send()
        try:
            with self._open(request, timeout=20) as reply:
                data = reply.read(262145)
            if len(data) > 262144:
                raise ValueError()
            result = json.loads(data, object_pairs_hook=unique_fields)
            if result.get("model") != self.route.model:
                raise ValueError()
            usage = result.get("usage")
            if isinstance(usage, dict):
                for field, wire in (
                    ("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens"),
                    ("total_tokens", "total_tokens"),
                ):
                    count = usage.get(wire)
                    if type(count) is int and 0 <= count < 2**63:
                        self.usage[field] = count
            choices = result["choices"]
            if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
                raise ValueError()
            message = choices[0]["message"]["content"]
            if not isinstance(message, str) or not message.strip() or len(message) > 20000:
                raise ValueError()
            return message
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 429:
                raise ProviderQuotaExceeded("Provider declined due to quota") from None
            raise ProviderUnavailable("Provider response unavailable") from None
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
            raise ProviderUnavailable("Provider response unavailable") from None


def complete_reviewed_routes(routes, prompt, classification, reserve, dispatch):
    """Share the preflight quota across routes to the same upstream account.

    Dispatch owns the existing authorization boundary and credential loading.
    An ambiguous dispatch failure ends the attempt.
    """
    exhausted = set()
    for route in routes:
        if route not in APPROVED_ROUTES or classification not in route.allowed_data:
            continue
        if route.quota_group in exhausted:
            continue
        if not reserve(route.quota_group):
            exhausted.add(route.quota_group)
            continue
        try:
            return dispatch(route, prompt, classification)
        except ProviderQuotaExceeded:
            exhausted.add(route.quota_group)
    raise ProviderUnavailable("No reviewed free provider is currently available")
