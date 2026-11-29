"""Private, bounded recommendation snapshot storage."""

import json
import time

from aegis.storage.database import DATABASE_PATH, connect

MAX_BYTES = 262144
MAX_CANDIDATES = 30
RANKING_VERSION = "loaded-title-v1"


class RecommendationConflict(Exception):
    pass


def current_evidence(c, user_id):
    profile = c.execute("""
        SELECT revision
        FROM career_profiles
        WHERE user_id = ?
    """, (user_id,)).fetchone()

    resume = c.execute("""
        SELECT id, revision
        FROM resume_versions
        WHERE user_id = ?
          AND is_active = 1
    """, (user_id,)).fetchone()

    return {
        "profile_revision": (
            profile["revision"] if profile else 0
        ),
        "resume_id": resume["id"] if resume else None,
        "resume_revision": (
            resume["revision"] if resume else None
        ),
    }


def validate_snapshot(payload):
    if not isinstance(payload, dict):
        raise ValueError("Invalid recommendation snapshot")

    expected = {
        "ranking_version", "scope", "evidence",
        "candidates", "feedback",
    }

    if set(payload) != expected:
        raise ValueError("Invalid snapshot fields")

    if payload["ranking_version"] != RANKING_VERSION:
        raise ValueError("Unsupported ranking version")

    if payload["scope"] != "loaded_candidates":
        raise ValueError("Invalid recommendation scope")

    evidence = payload["evidence"]

    if not isinstance(evidence, dict) or set(evidence) != {
        "profile_revision", "resume_id", "resume_revision"
    }:
        raise ValueError("Invalid evidence revision")

    revision = evidence["profile_revision"]

    if type(revision) is not int or revision < 0:
        raise ValueError("Invalid profile revision")

    resume_id = evidence["resume_id"]
    resume_revision = evidence["resume_revision"]

    if resume_id is None:
        if resume_revision is not None:
            raise ValueError("Invalid resume revision")
    elif (
        not isinstance(resume_id, str)
        or not 1 <= len(resume_id) <= 128
        or type(resume_revision) is not int
        or resume_revision < 1
    ):
        raise ValueError("Invalid resume evidence")

    candidates = payload["candidates"]
    feedback = payload["feedback"]

    if (
        not isinstance(candidates, list)
        or len(candidates) > MAX_CANDIDATES
        or not isinstance(feedback, dict)
    ):
        raise ValueError("Invalid candidate scope")

    identifiers = set()

    for item in candidates:
        if not isinstance(item, dict) or set(item) != {
            "id", "score", "coverage", "listing_sha256"
        }:
            raise ValueError("Invalid candidate")

        identifier = item["id"]

        if (
            not isinstance(identifier, str)
            or not 1 <= len(identifier) <= 128
            or identifier in identifiers
        ):
            raise ValueError("Invalid candidate identifier")

        identifiers.add(identifier)

        for key in ("score", "coverage"):
            value = item[key]

            if key == "score" and value is None:
                continue

            if (
                type(value) not in (int, float)
                or not 0 <= value <= 100
            ):
                raise ValueError("Invalid ranking evidence")

        digest = item["listing_sha256"]

        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(
                char not in "0123456789abcdef"
                for char in digest
            )
        ):
            raise ValueError("Invalid listing digest")

    if not set(feedback).issubset(identifiers):
        raise ValueError("Feedback outside candidate scope")

    for item in feedback.values():
        if not isinstance(item, dict) or set(item) != {
            "dismissed", "preference"
        }:
            raise ValueError("Invalid feedback fields")

        if type(item["dismissed"]) is not bool:
            raise ValueError("Invalid dismissal")

        if (
            type(item["preference"]) is not int
            or item["preference"] not in (-1, 0, 1)
        ):
            raise ValueError("Invalid preference")

    raw = json.dumps(
        payload, ensure_ascii=False,
        allow_nan=False, separators=(",", ":"),
    )

    if len(raw.encode("utf-8")) > MAX_BYTES:
        raise ValueError("Snapshot exceeds storage limit")

    return raw


def get_snapshot(user_id, path=DATABASE_PATH):
    with connect(path) as c:
        row = c.execute("""
            SELECT payload, revision, updated_at
            FROM recommendation_snapshots
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        if row is None:
            return None

        payload = json.loads(row["payload"])

        return {
            "snapshot": payload,
            "revision": row["revision"],
            "updated_at": row["updated_at"],
            "profile_resume_stale": (
                payload["evidence"] !=
                current_evidence(c, user_id)
            ),
        }


def save_snapshot(
    user_id, payload, expected_revision,
    path=DATABASE_PATH,
):
    raw = validate_snapshot(payload)

    if (
        type(expected_revision) is not int
        or expected_revision < 0
    ):
        raise ValueError("Invalid snapshot revision")

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        if payload["evidence"] != current_evidence(c, user_id):
            raise RecommendationConflict(
                "Profile or resume changed"
            )

        row = c.execute("""
            SELECT revision FROM recommendation_snapshots
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        revision = row["revision"] if row else 0

        if revision != expected_revision:
            raise RecommendationConflict(
                "Recommendation snapshot changed"
            )

        c.execute("""
            INSERT INTO recommendation_snapshots (
                user_id, payload, revision, updated_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                payload = excluded.payload,
                revision = excluded.revision,
                updated_at = excluded.updated_at
        """, (
            user_id, raw, revision + 1, int(time.time())
        ))

        return {"revision": revision + 1}
