import socket
import threading

import pytest

from aegis.distributed import memory_host
from aegis.distributed.memory_protocol import (
    decode,
    process,
)
from aegis.distributed.memory_server import (
    Server,
    Session,
)
from aegis.security.gateway import ProviderUnavailable


def records():
    return [{
        "source": "memory",
        "id": "synthetic-record",
        "revision": 1,
        "updated_at": 1,
        "title": "Remote engineering",
        "content": "Synthetic preference",
    }]


def private(monkeypatch):
    monkeypatch.setenv("AEGIS_MEMORY_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")


def test_health_contract():
    assert process({
        "operation": "health",
    }) == {"status": "ok"}


def test_rank_contract():
    result = process({
        "operation": "rank",
        "query": "engineering",
        "candidates": records(),
        "limit": 8,
    })

    assert len(result["matches"]) == 1


def test_unknown_operation():
    with pytest.raises(ValueError):
        process({
            "operation": "execute",
        })


def test_duplicate_fields():
    with pytest.raises(ValueError):
        decode(b'{"operation":"health","operation":"rank"}')


def test_real_unix_transport(tmp_path, monkeypatch):
    import tempfile
    from pathlib import Path

    private(monkeypatch)

    # Unix socket paths have a small platform limit.
    with tempfile.TemporaryDirectory(
        prefix="aegis-memory-",
        dir="/tmp",
    ) as directory:
        address = str(
            Path(directory) / "memory.sock"
        )

        with Server(address, Session) as server:
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )
            thread.start()

            original = memory_host.exchange

            monkeypatch.setattr(
                memory_host,
                "exchange",
                lambda request: original(
                    request, address,
                ),
            )

            try:
                memory_host.health()

                result = memory_host.rank(
                    "engineering",
                    records(),
                    8,
                )

                assert len(result) == 1

                assert result[0]["id"] == (
                    "synthetic-record"
                )

            finally:
                server.shutdown()
                thread.join(timeout=5)


def test_worker_unavailable(monkeypatch):
    private(monkeypatch)

    def fail(request):
        raise ConnectionRefusedError()

    monkeypatch.setattr(
        memory_host, "exchange", fail,
    )

    with pytest.raises(ProviderUnavailable):
        memory_host.rank(
            "engineering", records(), 8,
        )


def test_tampered_response(monkeypatch):
    private(monkeypatch)

    monkeypatch.setattr(
        memory_host,
        "exchange",
        lambda request: {"matches": []},
    )

    with pytest.raises(ProviderUnavailable):
        memory_host.rank(
            "engineering", records(), 8,
        )


@pytest.mark.parametrize(
    "variable,value",
    [
        ("AEGIS_RUNTIME_MODE", "public"),
        ("AEGIS_DEMO_MODE", "1"),
        ("AEGIS_PUBLIC_DEMO", "1"),
        ("AEGIS_MEMORY_SERVICE", "invalid"),
    ],
)
def test_guest_and_invalid_runtime(
    monkeypatch, variable, value,
):
    private(monkeypatch)

    monkeypatch.setenv(variable, value)

    with pytest.raises(ProviderUnavailable):
        memory_host.rank(
            "engineering", records(), 8,
        )
