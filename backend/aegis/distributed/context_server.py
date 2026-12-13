"""Networkless MCP service. The dedicated volume is mounted only by Owner and context."""
import os
import stat
import socket
import socketserver
import struct
from pathlib import Path
from threading import BoundedSemaphore

from aegis.distributed.context_mcp import serve

ADDRESS = '/context-ipc/context.sock'


def check_peer(connection):
    if hasattr(socket, 'SO_PEERCRED'):
        _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    elif os.uname().sysname == 'Darwin':
        import ctypes
        user, group = ctypes.c_uint(), ctypes.c_uint()
        if ctypes.CDLL(None).getpeereid(connection.fileno(), ctypes.byref(user), ctypes.byref(group)):
            raise PermissionError()
        uid = user.value
    elif hasattr(connection, 'getpeereid'):
        uid, _ = connection.getpeereid()
    else:
        raise PermissionError()
    if uid != os.getuid():
        raise PermissionError()


class Session(socketserver.StreamRequestHandler):
    timeout = 3

    def handle(self):
        check_peer(self.connection)
        serve(self.rfile, self.wfile)


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    slots = BoundedSemaphore(4)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, request, address):
        # Never log MCP buffers or peer input.
        pass


if __name__ == '__main__':
    os.umask(0o077)
    address = Path(ADDRESS)
    directory = address.parent.stat()
    if directory.st_uid != os.getuid() or stat.S_IMODE(directory.st_mode) != 0o700:
        raise PermissionError("Unsafe context directory")
    try:
        previous = address.lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISSOCK(previous.st_mode) or previous.st_uid != os.getuid():
            raise PermissionError("Unexpected context path")
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(1)
            try:
                probe.connect(ADDRESS)
            except ConnectionRefusedError:
                address.unlink()
            else:
                raise RuntimeError("Context worker already running")
    with Server(ADDRESS, Session) as server:
        address.chmod(0o600)
        server.serve_forever()
