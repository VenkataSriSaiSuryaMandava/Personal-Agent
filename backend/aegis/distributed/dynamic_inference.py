"""Internal signed inference transport.

Only trusted, policy-authorized server callers may use this
module. No automatic retry and no local provider fallback.
"""

import json
import os
import ssl
import urllib.error
import urllib.request

from aegis.distributed.dispatch import pending
from aegis.distributed.inference_contract import issue
from aegis.distributed.inference_rpc import (
    canonical,
    load_key,
    URL,
)
from aegis.models.gemini import (
    RejectRedirects,
    StructuredResponse,
    unique_fields,
)
from aegis.security.gateway import (
    GatewayDenied,
    ProviderUnavailable,
    ProviderTimedOut,
    ProviderQuotaExceeded,
)
from aegis.security.rate_limit import RateLimitExceeded


DYNAMIC_URL = URL + "/reviewed"
MAX_ENVELOPE = 620000
MAX_RESPONSE = 160000


def validate_response(result, model, provider=None):
    fields = {"model", "message", "usage"}
    if provider is not None:
        fields.add("provider")
    if type(result) is not dict or set(result) != fields or result.get("provider") != provider:
        raise ValueError("Invalid inference response")

    if result["model"] != model:
        raise ValueError("Model mismatch")

    text = result["message"]
    usage = result["usage"]

    if (
        type(text) is not str
        or not text.strip()
        or len(text) > 20000
        or type(usage) is not dict
        or not set(usage).issubset({
            "input_tokens",
            "output_tokens",
            "total_tokens",
        })
        or any(
            type(value) is not int
            or not 0 <= value <= 2000000
            for value in usage.values()
        )
    ):
        raise ValueError("Invalid inference response")

    return StructuredResponse(text, usage)


def remote_reviewed(
    purpose,
    classification,
    model,
    prompt,
    *,
    recheck,
    dispatch_recheck=None,
    provider=None,
):
    if dispatch_recheck is None:
        dispatch_recheck = recheck

    if not callable(dispatch_recheck):
        raise GatewayDenied("Dispatch authorization required")

    if not callable(recheck):
        raise GatewayDenied("Authorization required")

    recheck()

    try:
        key = load_key(
            os.environ["AEGIS_INFERENCE_RPC_KEY_FILE"],
        )

        tls = ssl.create_default_context(
            cafile=os.environ["AEGIS_INFERENCE_RPC_CA_FILE"],
        )
        tls.minimum_version = ssl.TLSVersion.TLSv1_2

        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            RejectRedirects(),
            urllib.request.HTTPSHandler(context=tls),
        )

        envelope = issue(
            key,
            purpose=purpose,
            classification=classification,
            model=model,
            provider=provider,
            payload={"prompt": prompt},
        )

        body = canonical(envelope)

        if len(body) > MAX_ENVELOPE:
            raise GatewayDenied("Inference request too large")

        request = urllib.request.Request(
            DYNAMIC_URL,
            data=body,
            headers={
                "Content-Type": "application/json",
            },
            method="POST",
        )

        with pending(key, envelope, dispatch_recheck):
            with opener.open(
                request, timeout=40,
            ) as response:
                raw = response.read(MAX_RESPONSE + 1)

        if len(raw) > MAX_RESPONSE:
            raise ValueError("Response exceeds limit")

        result = validate_response(
            json.loads(
                raw,
                object_pairs_hook=unique_fields,
            ),
            model,
            provider,
        )

    except urllib.error.HTTPError as exc:
        status = exc.code
        provider_quota = False

        if status == 429 and provider in (None, "gemini"):
            try:
                raw = exc.read(1025)
                if raw and len(raw) <= 1024:
                    provider_quota = (
                        json.loads(raw) == {
                            "error": "provider_quota"
                        }
                    )
            except (OSError, ValueError, TypeError, AttributeError):
                pass

        exc.close()

        if status == 403:
            raise GatewayDenied(
                "Inference denied"
            ) from None

        if status == 429 and provider_quota:
            raise ProviderQuotaExceeded(
                "Gemini provider quota exceeded"
            ) from None

        if status == 429:
            raise RateLimitExceeded(
                "Inference quota reached"
            ) from None

        if status == 504:
            raise ProviderTimedOut(
                "Inference timed out"
            ) from None

        raise ProviderUnavailable(
            "Inference unavailable"
        ) from None

    except TimeoutError:
        raise ProviderTimedOut(
            "Inference timed out"
        ) from None

    except (
        OSError, ValueError, TypeError,
        KeyError, AttributeError, RuntimeError,
        RecursionError,
    ):
        raise ProviderUnavailable(
            "Inference unavailable"
        ) from None

    recheck()

    return result
