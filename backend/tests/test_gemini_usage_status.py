import sqlite3
from contextlib import closing

from aegis.distributed.inference_rpc import ReplayGuard
from aegis.security.rate_limit import reserve_usage


def test_usage_is_read_only(tmp_path):
    path = tmp_path / "ledger.db"
    guard = ReplayGuard(b"q"*32, path)
    now = 100000

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        reserve_usage(db, now-10)
        reserve_usage(db, now-100)
        reserve_usage(
            db, now-10,
            quota_group="unrelated",
        )

    result = guard.usage_status(now=now)

    assert result == guard.usage_status(now=now)

    assert result["minute"] == {
        "used": 1,
        "limit": 15,
        "remaining": 14,
        "next_release_at": now+50,
    }

    assert result["day"]["used"] == 2
    assert result["day"]["limit"] == 500
    assert result["day"]["remaining"] == 498
    assert result["reported_input_tokens"] is None

    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM api_usage"
        ).fetchone()[0] == 3


def test_empty_usage(tmp_path):
    guard = ReplayGuard(b"q"*32, tmp_path / "empty.db")
    result = guard.usage_status(now=100000)

    assert result["minute"]["used"] == 0
    assert result["minute"]["remaining"] == 15
    assert result["minute"]["next_release_at"] is None
    assert result["day"]["remaining"] == 500


def test_usage_window_expiry(tmp_path):
    path = tmp_path / "window.db"
    guard = ReplayGuard(b"q"*32, path)

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        reserve_usage(db, 100000)

    assert guard.usage_status(
        now=100059
    )["minute"]["used"] == 1

    assert guard.usage_status(
        now=100060
    )["minute"]["used"] == 0

    assert guard.usage_status(
        now=186400
    )["day"]["used"] == 0


def test_provider_cooldown(tmp_path):
    path = tmp_path / "cooldown.db"
    guard = ReplayGuard(b"q"*32, path)

    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO upstream_backoff VALUES (?, ?)",
            ("gemini", 100060),
        )

    assert guard.usage_status(
        now=100000
    )["provider_cooldown_until"] == 100060

    assert guard.usage_status(
        now=100060
    )["provider_cooldown_until"] is None


def test_reported_tokens_are_not_estimated(tmp_path):
    path = tmp_path / "tokens.db"
    guard = ReplayGuard(b"q"*32, path)

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            INSERT INTO dispatch_usage
            (nonce,created_at,model,status,input_tokens)
            VALUES ('fixture',99990,'fixture','completed',42)
        """)

        db.execute("""
            INSERT INTO dispatch_routes
            VALUES ('fixture','gemini','gemini','gemini')
        """)

    result = guard.usage_status(now=100000)

    assert result["reported_input_tokens"] == 42
    assert result["token_report_count"] == 1
