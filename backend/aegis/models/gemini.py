import json
import re
import urllib.request
from dataclasses import dataclass

from aegis.security.runtime_policy import ai_enabled


class InvalidStructuredResponse(ValueError):
    """Provider response was missing, incomplete or invalid."""


@dataclass(frozen=True)
class StructuredResponse:
    text: str
    usage: dict[str, int]


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("Duplicate provider field")
        fields[key] = value
    return fields


class RejectRedirects(urllib.request.HTTPRedirectHandler):

    def redirect_request(self, req, fp, code, msg,
                         headers, newurl):
        raise RuntimeError("Provider redirect rejected")


class GeminiProvider:

    BASE_URL = (
        "https://generativelanguage.googleapis.com/v1beta/models"
    )

    def __init__(self, api_key: str, model: str):

        if not api_key.strip():
            raise ValueError("Gemini API key is required")

        if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
            raise ValueError("Invalid Gemini model identifier")

        self.before_send = None
        self.usage = {}
        self._api_key = api_key
        self._model = model

        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            RejectRedirects(),
        )

    def complete(self, prompt: str) -> str:
        return self._generate(prompt)

    def complete_structured(self, prompt: str, schema: dict, instructions: str) -> StructuredResponse:
        return self._generate(prompt, schema=schema, instructions=instructions)

    def complete_grounded_search(self, query):
        """One explicitly authorized grounded search request."""
        import os

        from aegis.services.grounded_job_search import (
            INSTRUCTIONS,
            normalize_grounding,
            validate_query,
        )

        if (
            not ai_enabled()
            or os.getenv("AEGIS_GROUNDED_SEARCH", "0") != "1"
            or self.before_send is None
        ):
            raise RuntimeError("Grounded search disabled")

        validate_query(query)

        payload = {
            "systemInstruction": {
                "parts": [{"text": INSTRUCTIONS}],
            },
            "contents": [{
                "role": "user",
                "parts": [{"text": query}],
            }],
            "tools": [{"google_search": {}}],
            "generationConfig": {
                "temperature": 0,
                "maxOutputTokens": 2048,
            },
        }

        request = urllib.request.Request(
            f"{self.BASE_URL}/{self._model}:generateContent",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,
            },
            method="POST",
        )

        self.usage = {}

        self.before_send()

        with self._opener.open(
            request, timeout=30,
        ) as response:
            raw = response.read(1_048_577)

        if len(raw) > 1_048_576:
            raise InvalidStructuredResponse(
                "Grounded response too large"
            )

        try:
            data = json.loads(
                raw,
                object_pairs_hook=unique_fields,
            )

            if type(data) is not dict:
                raise ValueError("Invalid provider envelope")

            self.usage = self._usage(data)

            result = normalize_grounding(data)

            text = json.dumps(
                result,
                ensure_ascii=False,
                separators=(",", ":"),
            )

            if len(text) > 20000:
                raise ValueError("Grounded result too large")

        except (
            ValueError,
            TypeError,
            KeyError,
            UnicodeError,
            RecursionError,
        ):
            raise InvalidStructuredResponse(
                "Invalid grounding evidence"
            ) from None

        return StructuredResponse(
            text,
            self.usage,
        )

    def _generate(self, prompt, *, schema=None, instructions=None):
        if not ai_enabled():
            raise RuntimeError(
                "AI is disabled in this deployment"
            )

        url = f"{self.BASE_URL}/{self._model}:generateContent"

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": 0.3,
                "maxOutputTokens": 1024,
            },
        }
        if schema is not None:
            payload["systemInstruction"] = {"parts": [{"text": instructions}]}
            payload["generationConfig"].update(
                temperature=0,
                maxOutputTokens=4096,
                responseMimeType="application/json",
                responseSchema=schema,
            )

        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,
            },
            method="POST",
        )

        self.usage = {}
        if self.before_send is not None:
            self.before_send()
        with self._opener.open(
            request,
            timeout=30 if schema is not None else 20,
        ) as response:

            raw = response.read(1_048_577)

        if len(raw) > 1_048_576:
            if schema is not None:
                raise InvalidStructuredResponse("Provider response too large")
            raise RuntimeError("Provider response too large")

        try:
            data = json.loads(raw, object_pairs_hook=unique_fields if schema is not None else None)
        except (ValueError, RecursionError):
            if schema is not None:
                raise InvalidStructuredResponse("Invalid provider JSON") from None
            raise

        if schema is not None and not isinstance(data, dict):
            raise InvalidStructuredResponse("Invalid provider envelope")
        # A billed response can have usage even when no candidate is usable.
        self.usage = self._usage(data)
        candidates = data.get("candidates", [])

        if schema is not None and (
            not isinstance(candidates, list) or len(candidates) != 1
            or not isinstance(candidates[0], dict) or candidates[0].get("finishReason") != "STOP"
        ):
            raise InvalidStructuredResponse("No complete structured response")

        if not candidates:
            raise RuntimeError("No model response")

        content = candidates[0].get("content", {})
        if schema is not None and not isinstance(content, dict):
            raise InvalidStructuredResponse("Invalid provider content")
        parts = content.get("parts", [])
        if schema is not None and (
            not isinstance(parts, list) or any(
                not isinstance(part, dict) or any(key not in {"text", "thought", "thoughtSignature"} for key in part)
                or not isinstance(part.get("text"), str)
                or type(part.get("thought", False)) is not bool
                for part in parts
            )
        ):
            raise InvalidStructuredResponse("Invalid structured response parts")

        text = "\n".join(
            part["text"]
            for part in parts
            if isinstance(part.get("text"), str)
            and not part.get("thought", False)
        )

        if not text.strip():
            if schema is not None:
                raise InvalidStructuredResponse("Empty structured response")
            raise RuntimeError("Empty model response")

        if schema is not None:
            return StructuredResponse(text, self.usage)
        return text

    @staticmethod
    def _usage(data):
        reported = data.get("usageMetadata", {})
        reported = reported if isinstance(reported, dict) else {}
        usage = {
            label: reported[key] for key, label in (
                ("promptTokenCount", "input_tokens"),
                ("candidatesTokenCount", "output_tokens"),
                ("totalTokenCount", "total_tokens"),
            ) if type(reported.get(key)) is int and 0 <= reported[key] <= 2_000_000
        }
        return usage
