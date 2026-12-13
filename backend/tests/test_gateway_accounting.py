"""Synthetic inference accounting tests. No network requests."""

import sqlite3

import pytest

from aegis.distributed.inference_rpc import ReplayGuard
from aegis.security.rate_limit import UsageStorageUnavailable


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "synthetic-ledger.sqlite3"
    guard = ReplayGuard(b"x" * 32, path)

    guard.reserve({
        "nonce": "a" * 32,
        "model": "synthetic-model",
    })

    return guard, path


def row(path):
    with sqlite3.connect(path) as db:
        return db.execute("""
            SELECT status, input_tokens, output_tokens,
                   total_tokens, elapsed_ms
            FROM dispatch_usage
            WHERE nonce = ?
        """, ("a" * 32,)).fetchone()


def test_completed_accounting(ledger):
    guard, path = ledger

    guard.finish(
        "a" * 32,
        "completed",
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "total_tokens": 120,
        },
        10,
    )

    assert row(path) == (
        "completed", 100, 20, 120, 10,
    )


def test_unknown_usage_remains_unknown(ledger):
    guard, path = ledger

    guard.finish(
        "a" * 32,
        "uncertain",
        {},
        10,
    )

    assert row(path) == (
        "uncertain", None, None, None, 10,
    )


def test_missing_reservation_rejected(ledger):
    guard, path = ledger

    with pytest.raises(UsageStorageUnavailable):
        guard.finish(
            "b" * 32, "completed", {}, 10,
        )

    assert row(path)[0] == "pending"


def test_duplicate_completion_rejected(ledger):
    guard, path = ledger

    guard.finish(
        "a" * 32,
        "completed",
        {"total_tokens": 120},
        10,
    )

    with pytest.raises(UsageStorageUnavailable):
        guard.finish(
            "a" * 32,
            "completed",
            {"total_tokens": 0},
            10,
        )

    assert row(path)[3] == 120


def test_restart_recovery_preserves_uncertainty(ledger):
    guard, path = ledger

    guard.recover_interrupted()

    assert row(path)[0] == "uncertain"

    with pytest.raises(UsageStorageUnavailable):
        guard.finish(
            "a" * 32, "completed", {}, 10,
        )

    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM api_usage"
        ).fetchone()[0] == 1


@pytest.mark.parametrize(
    "usage",
    [
        {"input_tokens": -1},
        {"output_tokens": True},
        {"total_tokens": "100"},
        {"total_tokens": 1.5},
        {"total_tokens": 2**63},
    ],
)
def test_invalid_usage_rejected(ledger, usage):
    guard, path = ledger

    with pytest.raises(UsageStorageUnavailable):
        guard.finish(
            "a" * 32, "completed", usage, 10,
        )

    assert row(path)[0] == "pending"


@pytest.mark.parametrize(
    "elapsed", [-1, True, 1.5, "10", 2**63],
)
def test_invalid_duration_rejected(ledger, elapsed):
    guard, path = ledger

    with pytest.raises(UsageStorageUnavailable):
        guard.finish(
            "a" * 32, "completed", {}, elapsed,
        )

    assert row(path)[0] == "pending"


def test_invalid_status_rejected(ledger):
    guard, path = ledger

    with pytest.raises(UsageStorageUnavailable):
        guard.finish(
            "a" * 32, "refunded", {}, 10,
        )

    assert row(path)[0] == "pending"
