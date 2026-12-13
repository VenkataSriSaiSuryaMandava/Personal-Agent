"""Bounded newline-framed Scheduler stream.

One stream retains unread bytes between messages.
A shared deadline bounds the complete session.
"""

import json
import time

from aegis.distributed.assistant_protocol import encode, unique

from aegis.distributed.scheduler_protocol import MAX_REQUEST

MAX_MESSAGE = MAX_REQUEST


SESSION_DEADLINE = 3
MAX_MESSAGES = 6


def reject_constant(value):
    raise ValueError("Non-finite JSON value")


class Stream:
    def __init__(self, connection, deadline=None):
        self.connection = connection
        self.buffer = bytearray()

        self.deadline = (
            deadline
            if deadline is not None
            else time.monotonic() + SESSION_DEADLINE
        )

        self.received = 0
        self.sent = 0

    def remaining(self):
        remaining = self.deadline - time.monotonic()

        if remaining <= 0:
            raise TimeoutError("Scheduler session deadline exceeded")

        return remaining

    def receive(self):
        if self.received >= MAX_MESSAGES:
            raise ValueError("Receive message limit exceeded")

        while True:
            self.remaining()

            position = self.buffer.find(bytes([10]))

            if position >= 0:
                if position + 1 > MAX_MESSAGE:
                    raise ValueError("Message too large")

                raw = bytes(self.buffer[:position])

                del self.buffer[:position + 1]

                result = json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=unique,
                    parse_constant=reject_constant,
                )

                self.received += 1

                return result

            if len(self.buffer) >= MAX_MESSAGE:
                raise ValueError("Message too large")

            self.connection.settimeout(
                self.remaining()
            )

            chunk = self.connection.recv(
                min(
                    4096,
                    MAX_MESSAGE - len(self.buffer),
                )
            )

            if not chunk:
                raise ValueError("Incomplete message")

            self.buffer.extend(chunk)

    def send(self, payload):
        if self.sent >= MAX_MESSAGES:
            raise ValueError("Send message limit exceeded")

        raw = encode(payload) + bytes([10])

        if len(raw) > MAX_MESSAGE:
            raise ValueError("Message too large")

        self.connection.settimeout(
            self.remaining()
        )

        self.connection.sendall(raw)

        self.sent += 1
