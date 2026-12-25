"""Independent TLS service using signed provider routes and outbound policy."""
import json
from aegis.distributed import gemini_review
import os
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from pathlib import Path

from aegis.distributed.dispatch import confirm
from aegis.distributed.inference_rpc import PATH, ReplayGuard, load_key
from aegis.models.gemini import (
    unique_fields,
    InvalidStructuredResponse,
)
from aegis.policy import DataClass
from aegis.security.gateway import ProviderQuotaExceeded, ProviderTimedOut
from aegis.distributed.dynamic_inference import MAX_ENVELOPE
from aegis.models.gemini import GeminiProvider
from aegis.models import openai_compatible
from aegis.security.prompts import TRUSTED_PROMPTS
from aegis.security.gateway import GatewayContext, GatewayDenied, OutboundGateway, ProviderUnavailable
from aegis.security.runtime_policy import ai_enabled
from aegis.security.rate_limit import RateLimitExceeded, UsageStorageUnavailable
from aegis.distributed import provider_vault
import sqlite3


def require_enabled():
    if (not ai_enabled() or os.getenv('AEGIS_CLOUD_ENABLED') != '1'
            or os.getenv('AEGIS_RUNTIME_MODE') != 'private'
            or os.getenv('AEGIS_DEMO_MODE','0') != '0'
            or os.getenv('AEGIS_EMERGENCY_STOP','0') != '0'
            or not Path('/rpc-control/enabled').is_file()):
        raise GatewayDenied('Inference service disabled')


def handler(guard, enabled=require_enabled, provider_factory=None):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def log_message(self, *args):
            pass

        def reply(self, status, result):
            data = json.dumps(result).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.reply(200, {'status':'alive'}) if self.path == '/health' else self.reply(404, {'error':'not_found'})

        def do_POST(self):
            if self.path == provider_vault.PATH:
                return self.manage_provider_credentials()
            route = None
            try:
                enabled()
                dynamic = self.path == PATH + "/reviewed"

                if (self.path not in {PATH, PATH + "/reviewed"} or self.headers.get('Transfer-Encoding')
                        or len(self.headers.get_all('Content-Length',[])) != 1
                        or self.headers.get_content_type() != 'application/json'):
                    raise ValueError()
                size = int(self.headers['Content-Length'])
                limit = MAX_ENVELOPE if dynamic else 2048

                if not 0 < size <= limit:
                    raise ValueError()
                envelope = json.loads(self.rfile.read(size),object_pairs_hook=unique_fields)
                if dynamic:
                    claims, payload = guard.verify_dynamic(
                        envelope,
                    )
                    model = claims["model"]
                    prompt = payload["prompt"]
                else:
                    prompt, model = guard.verify(envelope)

                enabled()
                scoped = dynamic and claims["purpose"] in (
                    gemini_review.PROBE, gemini_review.NOTES
                )

                gemini_conversation = (
                    dynamic
                    and claims["purpose"] == "reviewed_conversation"
                    and claims.get("provider", "gemini") == "gemini"
                    and claims["classification"] in (
                        "public", "synthetic"
                    )
                )

                if os.getenv("AEGIS_GEMINI_SCOPED_ONLY") == "1":
                    if not (scoped or gemini_conversation):
                        raise GatewayDenied(
                            "Only approved Gemini purposes are enabled"
                        )
                    if claims.get("provider", "gemini") != "gemini":
                        raise GatewayDenied(
                            "Other providers are disabled"
                        )
                probe = scoped and claims["purpose"] == gemini_review.PROBE
                attempt = prompt if probe else None
                route = None
                if provider_factory is None:
                    classification = (
                        DataClass(claims["classification"]) if dynamic
                        else TRUSTED_PROMPTS[prompt].classification
                    )
                    if dynamic and claims["purpose"] == "public_job_search_v1":
                        raise GatewayDenied("Grounded search lacks a free-only approval")
                    selected_provider = claims.get("provider", "gemini") if dynamic else "gemini"
                    vault = provider_vault.configured_vault()
                    if scoped:
                        route, credential, prompt = gemini_review.authorize(
                            vault, claims["purpose"], model, classification, payload["prompt"])
                        revision = route.credential_revision
                    elif gemini_conversation:
                        route, credential, prompt = (
                            gemini_review.authorize_conversation(
                                vault, model, classification, prompt
                            )
                        )
                        revision = route.credential_revision
                    else:
                        route = openai_compatible.reviewed_route(selected_provider, model, classification)
                        revision, credential = vault.dispatch_credential(route.provider, model)
                    if route.credential_revision != revision:
                        raise GatewayDenied("Credential revision lacks a free-only review")
                    if route.provider == "gemini":
                        provider = GeminiProvider(api_key=credential, model=model)
                    else:
                        provider = openai_compatible.OpenAICompatibleProvider(route, credential)
                else:
                    provider = provider_factory(requested_model=model)
                reserved = False

                def before_request():
                    nonlocal reserved

                    if reserved:
                        raise GatewayDenied("Duplicate reservation")

                    enabled()
                    if route is None:
                        guard.reserve(envelope["claims"])
                    else:
                        guard.reserve(
                            envelope["claims"], quota_group=route.quota_group,
                            per_minute=route.per_minute, per_day=route.per_day,
                            provider=route.provider, upstream=route.upstream,
                        )
                    reserved = True

                def before_send():
                    confirm(guard.key, envelope)
                    enabled()
                    if time.time() >= envelope['claims']['expires']:
                        raise GatewayDenied('Inference authorization expired')
                    if (scoped or gemini_conversation) and route is not None:
                        vault.reviewed_credential(
                            attempt, expected=revision
                        )
                    elif route is not None:
                        vault.dispatch_credential(route.provider, model, expected_revision=revision)

                alternate = route is not None and route.provider != "gemini"
                if not alternate:
                    provider.before_send = before_send
                    gateway = OutboundGateway(provider, GatewayContext(cloud_enabled=True,scoped_grant=True), before_request=before_request)
                started = time.monotonic()
                status = "uncertain"
                try:
                    if alternate:
                        before_request()
                        message = provider.complete(prompt, classification=classification, before_send=before_send)
                    elif not dynamic:
                        message = gateway.complete(prompt)

                    elif scoped or claims["purpose"] == "reviewed_conversation":
                        message = gateway.complete_reviewed(
                            prompt,
                            DataClass(claims["classification"]),
                            retry_503=False,
                        )

                    elif claims["purpose"] == "public_job_analysis":
                        from aegis.services.public_job_intelligence import (
                            RESPONSE_SCHEMA,
                            INSTRUCTIONS,
                        )

                        response = gateway.complete_public_job(
                            prompt,
                            RESPONSE_SCHEMA,
                            INSTRUCTIONS,
                            retry_503=False,
                        )

                        message = response.text

                    elif claims["purpose"] == "public_job_extraction_v1":
                        from aegis.services.ai_job_extraction import (
                            RESPONSE_SCHEMA,
                            INSTRUCTIONS,
                        )

                        response = gateway.complete_public_job(
                            prompt,
                            RESPONSE_SCHEMA,
                            INSTRUCTIONS,
                            retry_503=False,
                        )

                        message = response.text

                    elif claims["purpose"] == "public_job_search_v1":
                        response = gateway.complete_grounded_search(
                            prompt,
                        )
                        message = response.text

                    elif claims["purpose"] == "candidate_match_v1":
                        response = gateway.complete_dispatched_candidate(
                            prompt,
                            confirm_consent=before_send,
                        )

                        message = response.text

                    else:
                        raise GatewayDenied(
                            "Inference purpose denied"
                        )

                    if probe and (message.strip() != "OK" or route is None):
                        raise GatewayDenied("Invalid synthetic response")
                    status = "completed"
                except ProviderQuotaExceeded:
                    status = "quota_declined"
                    raise
                except GatewayDenied:
                    status = "denied"
                    raise
                finally:
                    if reserved:
                        guard.finish(
                            envelope["claims"]["nonce"],
                            status,
                            provider.usage,
                            int((time.monotonic() - started) * 1000),
                        )
                enabled()
                if probe:
                    vault.reviewed_credential(attempt, activate=True, expected=revision)
                result = {'model':model,'message':message}

                if dynamic:
                    result["usage"] = provider.usage
                    if "provider" in claims:
                        result["provider"] = claims["provider"]
            except (GatewayDenied,ValueError,TypeError,KeyError,AttributeError,RecursionError):
                return self.reply(403, {'error':'denied'})
            except ProviderQuotaExceeded:
                if route is not None and route.provider == "gemini":
                    return self.reply(429, {'error':'provider_quota'})
                return self.reply(429, {'error':'rate_limit'})
            except RateLimitExceeded:
                return self.reply(429, {'error':'rate_limit'})
            except ProviderTimedOut:
                return self.reply(504, {'error':'timeout'})
            except (ProviderUnavailable,UsageStorageUnavailable,OSError,InvalidStructuredResponse):
                return self.reply(503, {'error':'unavailable'})
            self.reply(200,result)

        def manage_provider_credentials(self):
            try:
                if (
                    self.headers.get("Transfer-Encoding")
                    or len(self.headers.get_all("Content-Length", [])) != 1
                    or self.headers.get_content_type() != "application/json"
                ):
                    raise ValueError()
                length = int(self.headers["Content-Length"])
                if not 0 < length <= 16384:
                    raise ValueError()
                envelope = json.loads(self.rfile.read(length), object_pairs_hook=unique_fields)
                result = provider_vault.manage(
                    guard, envelope, provider_vault.configured_vault,
                    os.getenv("GEMINI_API_KEY", ""),
                )
                if "connections" in result:
                    try:
                        enabled()
                        active = True
                    except GatewayDenied:
                        active = False
                    for entry in result["connections"]:
                        if entry["provider"] == "gemini":
                            entry["gateway_ready"] = active
                            try:
                                entry["usage"] = guard.usage_status()
                            except UsageStorageUnavailable:
                                entry["usage"] = None
            except (GatewayDenied, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                return self.reply(403, {"error": "denied"})
            except (ProviderUnavailable, OSError, sqlite3.Error, ImportError):
                return self.reply(503, {"error": "unavailable"})
            self.reply(200, result)
    return Handler


class TLSServer(ThreadingHTTPServer):
    # Bound active connections; TLS handshake also has a finite timeout.
    daemon_threads = True
    def __init__(self, address, request_handler, tls):
        self.tls = tls
        self.slots = BoundedSemaphore(8)
        super().__init__(address, request_handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(3)
            try:
                with self.tls.wrap_socket(request, server_side=True) as secure:
                    super().process_request_thread(secure, client_address)
            except OSError:
                self.shutdown_request(request)
        finally:
            self.slots.release()


def main():
    guard = ReplayGuard(load_key('/rpc-config/rpc.key'), '/rpc-state/replay.sqlite3')
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain('/rpc-config/server.crt','/rpc-config/server.pem')
    with TLSServer(('gateway-internal',8443),handler(guard),tls) as server:
        # This deployment runs one ledger writer. Recover only after binding.
        guard.recover_interrupted()
        server.serve_forever()


if __name__ == '__main__':
    main()
