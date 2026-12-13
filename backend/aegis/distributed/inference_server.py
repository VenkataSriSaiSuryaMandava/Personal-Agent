"""Independent TLS service using the existing Gemini provider and outbound policy."""
import json
import os
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from pathlib import Path

from aegis.distributed.dispatch import confirm
from aegis.distributed.inference_rpc import PATH, ReplayGuard, load_key
from aegis.models.gemini import unique_fields
from aegis.models.registry import create_provider
from aegis.security.gateway import GatewayContext, GatewayDenied, OutboundGateway, ProviderUnavailable
from aegis.security.runtime_policy import ai_enabled
from aegis.security.rate_limit import RateLimitExceeded, UsageStorageUnavailable


def require_enabled():
    if (not ai_enabled() or os.getenv('AEGIS_CLOUD_ENABLED') != '1'
            or os.getenv('AEGIS_RUNTIME_MODE') != 'private'
            or os.getenv('AEGIS_DEMO_MODE','0') != '0'
            or os.getenv('AEGIS_EMERGENCY_STOP','0') != '0'
            or not Path('/rpc-control/enabled').is_file()):
        raise GatewayDenied('Inference service disabled')


def handler(guard, enabled=require_enabled, provider_factory=create_provider):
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
            try:
                enabled()
                if (self.path != PATH or self.headers.get('Transfer-Encoding')
                        or len(self.headers.get_all('Content-Length',[])) != 1
                        or self.headers.get_content_type() != 'application/json'):
                    raise ValueError()
                size = int(self.headers['Content-Length'])
                if not 0 < size <= 2048:
                    raise ValueError()
                envelope = json.loads(self.rfile.read(size),object_pairs_hook=unique_fields)
                prompt, model = guard.verify(envelope)
                enabled()
                provider = provider_factory(requested_model=model)
                def before_request():
                    enabled()
                    guard.reserve(envelope["claims"])

                def before_send():
                    confirm(guard.key, envelope)
                    enabled()
                    if time.time() >= envelope['claims']['expires']:
                        raise GatewayDenied('Inference authorization expired')

                provider.before_send = before_send
                gateway = OutboundGateway(provider, GatewayContext(cloud_enabled=True,scoped_grant=True), before_request=before_request)
                started = time.monotonic()
                status = "uncertain"
                try:
                    message = gateway.complete(prompt)
                    status = "completed"
                except GatewayDenied:
                    status = "denied"
                    raise
                finally:
                    guard.finish(envelope["claims"]["nonce"], status, provider.usage,
                                 int((time.monotonic() - started) * 1000))
                enabled()
                result = {'model':model,'message':message}
            except (GatewayDenied,ValueError,TypeError,KeyError,AttributeError,RecursionError):
                return self.reply(403, {'error':'denied'})
            except RateLimitExceeded:
                return self.reply(429, {'error':'rate_limit'})
            except (ProviderUnavailable,UsageStorageUnavailable,OSError):
                return self.reply(503, {'error':'unavailable'})
            self.reply(200,result)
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
