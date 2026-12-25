import sqlite3

import pytest

from aegis.security.rate_limit import (
    GEMINI_RPM,
    GEMINI_RPD,
    RateLimitExceeded,
    reserve_usage,
)


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")

    connection.execute("""
        CREATE TABLE api_usage (
            provider TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )
    """)

    connection.commit()
    connection.execute("BEGIN IMMEDIATE")

    yield connection

    connection.close()


def reserve_reviewed_gemini(db, now):
    reserve_usage(
        db,
        now,
        quota_group="gemini",
        per_minute=GEMINI_RPM,
        per_day=GEMINI_RPD,
    )


def test_minute_limit(db):
    for _ in range(15):
        reserve_reviewed_gemini(db, 100000)

    with pytest.raises(
        RateLimitExceeded,
        match="Per-minute",
    ):
        reserve_reviewed_gemini(db, 100000)


def test_minute_recovery(db):
    for _ in range(15):
        reserve_reviewed_gemini(db, 100000)

    reserve_reviewed_gemini(db, 100061)


def test_daily_limit(db):
    for index in range(500):
        reserve_reviewed_gemini(
            db,
            100000 + index * 61,
        )

    with pytest.raises(
        RateLimitExceeded,
        match="Daily",
    ):
        reserve_reviewed_gemini(
            db,
            100000 + 500 * 61,
        )


def test_daily_recovery(db):
    for index in range(500):
        reserve_reviewed_gemini(
            db,
            100000 + index * 61,
        )

    reserve_reviewed_gemini(db, 186401)


def test_explicit_provider_quota_preserved(db):
    for _ in range(2):
        reserve_usage(
            db,
            100000,
            quota_group="fixture",
            per_minute=2,
            per_day=10,
        )

    with pytest.raises(RateLimitExceeded):
        reserve_usage(
            db,
            100000,
            quota_group="fixture",
            per_minute=2,
            per_day=10,
        )


def test_shared_default_minute_limit(db):
    for _ in range(3):
        reserve_usage(db, 100000)

    with pytest.raises(
        RateLimitExceeded,
        match="Per-minute",
    ):
        reserve_usage(db, 100000)


def test_shared_default_daily_limit(db):
    for index in range(30):
        reserve_usage(db, 100000 + index * 61)

    with pytest.raises(
        RateLimitExceeded,
        match="Daily",
    ):
        reserve_usage(db, 100000 + 30 * 61)
