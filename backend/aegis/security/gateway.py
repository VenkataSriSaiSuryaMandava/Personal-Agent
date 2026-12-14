import logging
import time
import urllib.error

from dataclasses import dataclass
from typing import Callable

from aegis.models.base import ModelProvider
from aegis.models.gemini import InvalidStructuredResponse
from aegis.security.runtime_policy import ai_enabled
from aegis.policy import (
    Action,
    DataClass,
    Decision,
    Request,
    evaluate,
)
from aegis.security.prompts import (
    PromptId,
    TRUSTED_PROMPTS,
)


class GatewayDenied(Exception):
    """The requested operation violates security policy."""


class ProviderUnavailable(Exception):
    """The authorized provider could not complete the request."""


class ProviderQuotaExceeded(ProviderUnavailable):
    """The external provider rejected the request due to quota."""


class ProviderTimedOut(ProviderUnavailable):
    """The provider did not respond within the request timeout."""


class ProviderTemporarilyUnavailable(ProviderUnavailable):
    """The external provider returned a temporary service failure."""


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GatewayContext:
    # Must originate from trusted server-side configuration.
    # Never populate these values from an HTTP request or LLM.
    cloud_enabled: bool = False
    scoped_grant: bool = False
    emergency_stop: bool = False
    demo_mode: bool = False


class OutboundGateway:

    def __init__(
        self,
        provider: ModelProvider,
        context: GatewayContext,
        before_request: Callable[[], None] | None = None,
    ):
        self._provider = provider
        self._context = context
        self._before_request = before_request

    def complete(self, prompt_id: PromptId) -> str:

        if not self._context.cloud_enabled:
            raise GatewayDenied(
                "Cloud inference is disabled"
            )

        if not isinstance(prompt_id, PromptId):
            raise GatewayDenied(
                "Unknown or untrusted prompt"
            )

        prompt = TRUSTED_PROMPTS.get(prompt_id)

        if prompt is None:
            raise GatewayDenied(
                "Unknown or untrusted prompt"
            )

        decision = evaluate(
            Request(
                action=Action.CLOUD_INFERENCE,
                data=prompt.classification,
                scoped_grant=self._context.scoped_grant,
                stopped=self._context.emergency_stop,
                demo=self._context.demo_mode,
            )
        )

        if decision.decision is not Decision.ALLOW:
            raise GatewayDenied(decision.reason)

        return self._complete_prompt(prompt.text)

    def complete_reviewed(
        self, prompt: str, classification: DataClass,
        *, retry_503=True,
    ) -> str:
        """Only the owner-reviewed conversation service may call this entry point."""
        if not self._context.cloud_enabled or self._context.demo_mode:
            raise GatewayDenied("Reviewed conversation unavailable")
        decision = evaluate(Request(
            action=Action.CLOUD_INFERENCE,
            data=classification,
            scoped_grant=self._context.scoped_grant,
            stopped=self._context.emergency_stop,
        ))
        if decision.decision is not Decision.ALLOW:
            raise GatewayDenied(decision.reason)
        return self._complete_prompt(prompt, retry_503=retry_503)

    def complete_public_job(
        self, evidence, schema, instructions,
        *, retry_503=True,
    ):
        """Controlled entry point for a server-built public job evidence prompt."""
        decision = evaluate(Request(
            action=Action.CLOUD_INFERENCE,
            data=DataClass.PUBLIC,
            scoped_grant=self._context.scoped_grant,
            stopped=self._context.emergency_stop,
            demo=self._context.demo_mode,
        ))
        if not self._context.cloud_enabled or decision.decision is not Decision.ALLOW:
            raise GatewayDenied("Public job analysis unavailable")
        return self._complete_prompt(
            evidence,
            retry_503=retry_503,
            schema=schema,
            instructions=instructions,
        )

    def complete_grounded_search(self, query):
        """One reviewed public search through the signed gateway."""
        import os

        from aegis.services.job_search_queries import validate_query

        if (
            not ai_enabled()
            or os.getenv("AEGIS_GROUNDED_SEARCH", "0") != "1"
            or not self._context.cloud_enabled
            or not self._context.scoped_grant
            or self._context.demo_mode
            or self._context.emergency_stop
            or self._before_request is None
            or not callable(
                getattr(self._provider, "before_send", None)
            )
        ):
            raise GatewayDenied("Grounded search unavailable")

        decision = evaluate(Request(
            action=Action.CLOUD_INFERENCE,
            data=DataClass.PUBLIC,
            scoped_grant=self._context.scoped_grant,
            stopped=self._context.emergency_stop,
            demo=self._context.demo_mode,
        ))

        if decision.decision is not Decision.ALLOW:
            raise GatewayDenied("Grounded search denied")

        try:
            validate_query(query)
        except (ValueError, TypeError):
            raise GatewayDenied(
                "Unreviewed search query"
            ) from None

        self._before_request()

        try:
            response = self._provider.complete_grounded_search(
                query,
            )

        except (
            GatewayDenied,
            InvalidStructuredResponse,
            ProviderTimedOut,
        ):
            raise

        except urllib.error.HTTPError as error:
            status = error.code
            error.close()

            if status == 429:
                raise ProviderQuotaExceeded(
                    "Grounded search quota exceeded"
                ) from None

            raise ProviderUnavailable(
                "Grounded search unavailable"
            ) from None

        except TimeoutError:
            raise ProviderTimedOut(
                "Grounded search timed out"
            ) from None

        except Exception:
            raise ProviderUnavailable(
                "Grounded search unavailable"
            ) from None

        text = getattr(response, "text", None)

        if (
            type(text) is not str
            or not text.strip()
            or len(text) > 20000
        ):
            raise InvalidStructuredResponse(
                "Invalid grounded search result"
            )

        return response

    def complete_dispatched_candidate(
        self,
        prompt,
        *,
        confirm_consent,
    ):
        """Internal transport entry point.

        Requires a live, request-bound Owner consent callback.
        Does not authorize generic private cloud inference.
        """

        from aegis.services import candidate_ai as candidate
        from aegis.distributed.inference_contract import validate_payload

        if (
            not self._context.cloud_enabled
            or not self._context.scoped_grant
            or self._context.emergency_stop
            or self._context.demo_mode
            or self._before_request is None
            or not callable(confirm_consent)
        ):
            raise GatewayDenied(
                "Candidate processing unavailable"
            )

        validate_payload(
            "candidate_match_v1",
            "personal",
            {"prompt": prompt},
        )

        # The existing provider.before_send callback must
        # independently confirm the same single-use grant.
        if self._provider.before_send is not confirm_consent:
            raise GatewayDenied(
                "Live candidate consent required"
            )

        return self._complete_prompt(
            prompt,
            schema=candidate.RESPONSE_SCHEMA,
            instructions=candidate.INSTRUCTIONS,
            retry_503=False,
        )

    def complete_candidate_match(self, path, user_id, token, challenge, digest, *, approved, clock):
        """Narrow candidate-only route. Claim exact reviewed data before any provider call.

        This is not a generic private-data permission. No retry after a claim.
        """
        from aegis.services import candidate_ai as candidate

        if (not self._context.cloud_enabled or not self._context.scoped_grant
                or self._context.emergency_stop or self._context.demo_mode
                or self._before_request is not None):
            raise GatewayDenied("Candidate processing unavailable")
        snapshot = candidate.claim(path, user_id, token, challenge, digest,
                                   approved=approved, clock=clock)
        started = time.monotonic()
        response = None
        try:
            def check_dispatch():
                candidate.check_after_claim(path, user_id, token, snapshot, clock=clock, challenge=challenge)
                if time.monotonic() - started > 5:
                    raise ProviderTimedOut("Candidate dispatch deadline exceeded")

            check_dispatch()
            self._provider.before_send = check_dispatch
            response = self._complete_prompt(snapshot.prompt, schema=candidate.RESPONSE_SCHEMA,
                                             instructions=candidate.INSTRUCTIONS)
            if time.monotonic() - started > 35:
                raise ProviderTimedOut("Candidate request deadline exceeded")
            candidate.check_after_claim(path, user_id, token, snapshot, clock=clock)
            result = candidate.validate_result(response, snapshot)
        except Exception:
            candidate.finish(path, challenge, "failed", getattr(response, "usage", None))
            raise
        candidate.finish(path, challenge, "completed", response.usage)
        return {"assessment": result, "model": snapshot.model, "usage": response.usage,
                "purpose": candidate.PURPOSE, "digest": snapshot.digest,
                "resume_id": snapshot.resume_id, "resume_revision": snapshot.resume_revision,
                "job_id": snapshot.job_id, "job_revision": snapshot.job_revision,
                "status": "unverified_ai_assessment"}

    def _complete_prompt(
        self,
        prompt: str,
        retry_503: bool = False,
        schema: dict | None = None,
        instructions: str | None = None,
    ):

        attempts = 2 if retry_503 else 1
        started = time.monotonic()

        for attempt in range(attempts):

            if not ai_enabled():
                raise GatewayDenied(
                    "AI is disabled in this deployment"
                )

            # Recheck permissions and reserve usage before
            # every outbound request, including retries.
            if self._before_request is not None:
                self._before_request()

            try:
                response = (self._provider.complete(prompt) if schema is None else
                            self._provider.complete_structured(prompt, schema, instructions))

            except (GatewayDenied, InvalidStructuredResponse, ProviderTimedOut):
                raise

            except urllib.error.HTTPError as error:
                status = error.code
                error.close()

                logger.warning(
                    "Provider HTTP failure: status=%s attempt=%s",
                    status,
                    attempt + 1,
                )

                if status == 429:
                    raise ProviderQuotaExceeded(
                        "AI provider quota exceeded"
                    ) from None

                if status == 503:
                    if (
                        attempt + 1 < attempts
                        and time.monotonic() - started < 7
                    ):
                        time.sleep(1)
                        continue

                    raise ProviderTemporarilyUnavailable(
                        "AI provider temporarily unavailable"
                    ) from None

                raise ProviderUnavailable(
                    "AI provider request failed"
                ) from None

            except TimeoutError:
                logger.warning("Provider request timed out")

                raise ProviderTimedOut(
                    "AI provider request timed out"
                ) from None

            except urllib.error.URLError as error:
                if isinstance(error.reason, TimeoutError):
                    raise ProviderTimedOut(
                        "AI provider request timed out"
                    ) from None

                logger.warning("Provider network failure")

                raise ProviderUnavailable(
                    "AI provider network unavailable"
                ) from None

            except Exception:
                # Never expose raw provider exceptions.
                logger.warning("Provider request failed")

                raise ProviderUnavailable(
                    "AI provider request failed"
                ) from None

            text = response if schema is None else getattr(response, "text", None)
            if (
                not isinstance(text, str)
                or not text.strip()
                or len(text) > 20000
            ):
                logger.warning("Invalid provider response")

                if schema is not None:
                    raise InvalidStructuredResponse("Invalid structured response")
                raise ProviderUnavailable(
                    "Invalid provider response"
                )

            return response

        raise ProviderUnavailable(
            "AI provider request failed"
        )
