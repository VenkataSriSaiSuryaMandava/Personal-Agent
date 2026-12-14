"""Absolute deadlines and bounded task transport."""

import socket
import time

import pytest

from aegis.distributed.career_protocol import MAX_REQUEST
from aegis.distributed.career_stream import receive, send


def test_round_trip():
    left, right = socket.socketpair()

    with left, right:
        deadline = time.monotonic() + 3

        send(
            left,
            {"operation": "health"},
            deadline,
            MAX_REQUEST,
        )

        assert receive(
            right, deadline, MAX_REQUEST,
        ) == {"operation": "health"}


@pytest.mark.parametrize("payload", [
    b'{"a":1,"a":2}',
    b'{"a":NaN}',
    b'{"a":Infinity}',
    b'{"a":-Infinity}',
    b'{"a":1}' + bytes([10]) + b'{"a":2}',
])
def test_invalid_json_rejected(payload):
    left, right = socket.socketpair()

    with left, right:
        left.sendall(payload + bytes([10]))

        with pytest.raises(ValueError):
            receive(
                right,
                time.monotonic() + 3,
                MAX_REQUEST,
            )


def test_expired_deadline():
    left, right = socket.socketpair()

    with left, right:
        left.sendall(b"{}" + bytes([10]))

        with pytest.raises(TimeoutError):
            receive(
                right,
                time.monotonic() - 1,
                MAX_REQUEST,
            )


def test_incomplete_message():
    left, right = socket.socketpair()

    with left, right:
        left.sendall(b'{"a":')
        left.shutdown(socket.SHUT_WR)

        with pytest.raises(ValueError):
            receive(
                right,
                time.monotonic() + 3,
                MAX_REQUEST,
            )


def test_fragmented_message():
    class Connection:
        chunks = iter([
            b'{"oper',
            b'ation":"health"}',
            bytes([10]),
        ])

        def settimeout(self, value):
            assert 0 < value <= 3

        def recv(self, maximum):
            return next(self.chunks)

    assert receive(
        Connection(),
        time.monotonic() + 3,
        MAX_REQUEST,
    ) == {"operation": "health"}


def test_oversize_message():
    class Connection:
        def settimeout(self, value):
            pass

        def recv(self, maximum):
            return b"x" * maximum

    with pytest.raises(ValueError):
        receive(
            Connection(),
            time.monotonic() + 3,
            MAX_REQUEST,
        )


def test_shared_deadline_not_reset(monkeypatch):
    from aegis.distributed import career_stream

    values = iter([0.0, 1.0, 3.1])

    monkeypatch.setattr(
        career_stream.time,
        "monotonic",
        lambda: next(values),
    )

    class Connection:
        def settimeout(self, value):
            assert value > 0

        def recv(self, maximum):
            return b"x"

    with pytest.raises(TimeoutError):
        receive(Connection(), 3.0, MAX_REQUEST)
