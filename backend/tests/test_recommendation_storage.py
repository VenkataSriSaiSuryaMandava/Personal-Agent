from copy import deepcopy

import pytest

from aegis.storage.database import connect
from aegis.storage.migrations import initialize_database
from aegis.storage import recommendations as storage


@pytest.fixture
def database(tmp_path):
    tmp_path.chmod(0o700)
    path = tmp_path / "test.sqlite3"

    initialize_database(path)

    with connect(path) as c:
        c.execute("""
            INSERT INTO users (
                id, username, password_hash, created_at
            )
            VALUES (1, 'test-owner', 'test-hash', 1)
        """)

    return path


def payload():
    return {
        "ranking_version": storage.RANKING_VERSION,
        "scope": "loaded_candidates",
        "evidence": {
            "profile_revision": 0,
            "resume_id": None,
            "resume_revision": None,
        },
        "candidates": [{
            "id": "test-job",
            "score": 75,
            "coverage": 80,
            "listing_sha256": "a" * 64,
        }],
        "feedback": {
            "test-job": {
                "dismissed": False,
                "preference": 1,
            },
        },
    }


def test_schema_and_round_trip(database):
    initialize_database(database)

    with connect(database) as c:
        assert c.execute(
            "PRAGMA user_version"
        ).fetchone()[0] == 11

    assert storage.get_snapshot(1, database) is None

    assert storage.save_snapshot(
        1, payload(), 0, database
    ) == {"revision": 1}

    result = storage.get_snapshot(1, database)

    assert result["snapshot"] == payload()
    assert result["profile_resume_stale"] is False
    assert storage.get_snapshot(2, database) is None


def test_revision_conflict(database):
    storage.save_snapshot(1, payload(), 0, database)

    with pytest.raises(storage.RecommendationConflict):
        storage.save_snapshot(1, payload(), 0, database)

    assert storage.save_snapshot(
        1, payload(), 1, database
    ) == {"revision": 2}


def test_stale_evidence_rejected(database):
    data = payload()
    data["evidence"]["profile_revision"] = 99

    with pytest.raises(storage.RecommendationConflict):
        storage.save_snapshot(1, data, 0, database)

    assert storage.get_snapshot(1, database) is None


def test_feedback_scope_validation():
    data = payload()
    data["feedback"]["unknown-job"] = {
        "dismissed": True,
        "preference": 0,
    }

    with pytest.raises(ValueError):
        storage.validate_snapshot(data)


def test_candidate_limit():
    data = payload()
    original = data["candidates"][0]

    data["candidates"] = [
        dict(deepcopy(original), id=str(i))
        for i in range(31)
    ]

    with pytest.raises(ValueError):
        storage.validate_snapshot(data)


def test_invalid_score():
    data = payload()
    data["candidates"][0]["score"] = 101

    with pytest.raises(ValueError):
        storage.validate_snapshot(data)
