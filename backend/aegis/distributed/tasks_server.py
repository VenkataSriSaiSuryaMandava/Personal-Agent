"""Networkless task validation worker."""

import os
import socket
import socketserver
import time
import stat
from pathlib import Path
from threading import BoundedSemaphore

from aegis.distributed.context_server import check_peer
from aegis.distributed.tasks_protocol import (
    ADDRESS,
    MAX_REQUEST,
    MAX_RESPONSE,
    process,
)

from aegis.distributed.tasks_stream import (
    DEADLINE_SECONDS,
    receive as receive_frame,
    send as send_frame,
)


class Session(socketserver.BaseRequestHandler):
    def handle(self):
        deadline = time.monotonic() + DEADLINE_SECONDS

        try:
            check_peer(self.request)

            payload = receive_frame(
                self.request,
                deadline,
                MAX_REQUEST,
            )

            result = process(payload)

            send_frame(
                self.request,
                result,
                deadline,
                MAX_RESPONSE,
            )

        except (
            ValueError, TypeError, KeyError,
            OSError, RecursionError, UnicodeError,
        ):
            return


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    slots = BoundedSemaphore(2)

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
            super().process_request_thread(
                request, address,
            )
        finally:
            self.slots.release()

    def handle_error(self, request, address):
        # Never log private task payloads.
        pass


def main(address=ADDRESS):
    os.umask(0o077)

    target = Path(address)
    directory = target.parent.lstat()

    if (
        not stat.S_ISDIR(directory.st_mode)
        or directory.st_uid != os.getuid()
        or stat.S_IMODE(directory.st_mode) != 0o700
    ):
        raise PermissionError("Unsafe tasks directory")

    try:
        previous = target.lstat()
    except FileNotFoundError:
        pass
    else:
        if (
            not stat.S_ISSOCK(previous.st_mode)
            or previous.st_uid != os.getuid()
        ):
            raise PermissionError("Unexpected tasks socket")

        with socket.socket(
            socket.AF_UNIX,
        ) as probe:
            probe.settimeout(1)

            try:
                probe.connect(address)
            except ConnectionRefusedError:
                target.unlink()
            else:
                raise RuntimeError("Tasks worker already running")

    with Server(address, Session) as server:
        target.chmod(0o600)
        server.serve_forever()


if __name__ == "__main__":
    main()
