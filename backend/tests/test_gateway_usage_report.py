"""Read-only gateway accounting regression tests."""

import sqlite3
import time

import pytest

from aegis.distributed.inference_rpc import ReplayGuard
from aegis.distributed.usage_report import summarize
from aegis.security.rate_limit import UsageStorageUnavailable


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "usage.sqlite3"

    guard = ReplayGuard(b"x" * 32, path)

    return guard, path


def insert(guard, identifier, model="synthetic-model"):
    guard.reserve({
        "nonce": identifier * 32,
        "model": model,
    })


def test_empty_ledger(ledger):
    _, path = ledger

    result = summarize(path)

    assert result["reservations"] == 0
    assert result["outcomes"]["completed"] == 0
    assert result["quota"]["minute_remaining"] == 3
    assert result["quota"]["daily_remaining"] == 30
    assert result["billing"]["actual_cost"] is None
    assert result["billing"]["verified"] is False


def test_completed_usage(ledger):
    guard, path = ledger

    insert(guard, "a")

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

    result = summarize(path)

    assert result["reservations"] == 1
    assert result["outcomes"]["completed"] == 1

    assert result["reported_tokens"]["total_tokens"] == {
        "known_total": 120,
        "known_requests": 1,
        "unknown_requests": 0,
    }


def test_mixed_known_unknown_usage(ledger):
    guard, path = ledger

    insert(guard, "a")
    insert(guard, "b")

    guard.finish(
        "a" * 32,
        "completed",
        {"total_tokens": 120},
        10,
    )

    guard.finish(
        "b" * 32,
        "uncertain",
        {},
        20,
    )

    result = summarize(path)

    assert result["reservations"] == 2
    assert result["outcomes"]["uncertain"] == 1

    assert result["reported_tokens"]["total_tokens"] == {
        "known_total": 120,
        "known_requests": 1,
        "unknown_requests": 1,
    }

    assert result["billing"]["verified"] is False


def test_zero_distinct_from_unknown(ledger):
    guard, path = ledger

    insert(guard, "a")
    insert(guard, "b")

    guard.finish(
        "a" * 32,
        "denied",
        {"total_tokens": 0},
        5,
    )

    guard.finish(
        "b" * 32,
        "uncertain",
        {},
        10,
    )

    totals = summarize(path)["reported_tokens"]

    assert totals["total_tokens"] == {
        "known_total": 0,
        "known_requests": 1,
        "unknown_requests": 1,
    }


def test_pending_not_modified_by_report(ledger):
    guard, path = ledger

    insert(guard, "a")

    first = summarize(path)
    second = summarize(path)

    assert first["outcomes"]["pending"] == 1
    assert second["outcomes"]["pending"] == 1
    assert second["quota"]["daily_reserved"] == 1


def test_restart_uncertainty_preserves_quota(ledger):
    guard, path = ledger

    insert(guard, "a")
    guard.recover_interrupted()

    result = summarize(path)

    assert result["outcomes"]["uncertain"] == 1
    assert result["outcomes"]["pending"] == 0
    assert result["quota"]["daily_reserved"] == 1


def test_model_breakdown(ledger):
    guard, path = ledger

    insert(guard, "a", "synthetic-one")
    insert(guard, "b", "synthetic-two")

    result = summarize(path)

    assert result["models"]["synthetic-one"]["pending"] == 1
    assert result["models"]["synthetic-two"]["pending"] == 1


def test_reporting_window(ledger):
    guard, path = ledger

    insert(guard, "a")

    now = int(time.time())

    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE dispatch_usage SET created_at=?",
            (now - 2 * 86400,),
        )

    assert summarize(
        path, days=1, now=now,
    )["reservations"] == 0

    assert summarize(
        path, days=7, now=now,
    )["reservations"] == 1


def test_report_never_claims_provider_billing(ledger):
    _, path = ledger

    result = summarize(path)

    assert result["coverage"] == {
        "legacy_backend_usage_included": False,
        "provider_billing_included": False,
        "maximum_ledger_retention_days": 30,
    }


def test_report_does_not_expose_nonce(ledger):
    guard, path = ledger

    insert(guard, "a")

    result = summarize(path)

    assert "a" * 32 not in str(result)
    assert result["read_only"] is True


def test_reporting_does_not_modify_ledger(ledger):
    guard, path = ledger

    insert(guard, "a")

    before = path.read_bytes()

    summarize(path)

    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "days", [0, -1, 31, True, "7"],
)
def test_invalid_period(ledger, days):
    _, path = ledger

    with pytest.raises(ValueError):
        summarize(path, days=days)


def test_missing_ledger_not_created(tmp_path):
    path = tmp_path / "missing.sqlite3"

    with pytest.raises(UsageStorageUnavailable):
        summarize(path)

    assert not path.exists()


def test_invalid_status_rejected(ledger):
    guard, path = ledger

    insert(guard, "a")

    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE dispatch_usage SET status='invalid'"
        )

    with pytest.raises(UsageStorageUnavailable):
        summarize(path)
