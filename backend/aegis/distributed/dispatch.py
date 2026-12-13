"""One-request rendezvous. No session identity or Owner database leaves the backend."""
import hmac
import socket
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread

from aegis.distributed.context_server import check_peer
from aegis.security.gateway import GatewayDenied

DIRECTORY = Path('/dispatch')


def proof(key, envelope):
    return hmac.digest(key, b'dispatch-v1:' + envelope['signature'].encode('ascii'), 'sha256')


@contextmanager
def pending(key, envelope, recheck):
    """Keep a grant reachable only for the lifetime of this outbound TLS call."""
    address = DIRECTORY / envelope['claims']['nonce']
    done = Event()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(address))
        try:
            address.chmod(0o600)
            server.listen(1)
            server.settimeout(0.1)

            def authorize():
                try:
                    while not done.is_set():
                        try:
                            peer, _ = server.accept()
                        except TimeoutError:
                            continue
                        with peer:
                            peer.settimeout(1)
                            check_peer(peer)
                            recheck()
                            if not done.is_set() and time.time() < envelope['claims']['expires']:
                                peer.sendall(proof(key, envelope))
                        return
                except Exception:
                    # A failed session/settings check closes the connection without proof.
                    return

            thread = Thread(target=authorize, daemon=True)
            thread.start()
            try:
                yield
            finally:
                done.set()
                thread.join(timeout=0.25)
        finally:
            address.unlink(missing_ok=True)


def confirm(key, envelope):
    start = time.monotonic()
    try:
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(2)
            peer.connect(str(DIRECTORY / envelope['claims']['nonce']))
            check_peer(peer)
            response = peer.recv(32, socket.MSG_WAITALL)
        if (time.monotonic() - start < 2 and time.time() < envelope['claims']['expires']
                and hmac.compare_digest(response, proof(key, envelope))):
            return
    except OSError:
        pass
    raise GatewayDenied('Dispatch permission unavailable')
