"""Persist verified public posting evidence separately from career records."""

import json
from hashlib import sha256

from aegis.storage.database import connect


# Bind evidence to the posting identity and all persisted publisher metadata,
# not just its description. Observation timestamps are intentionally excluded.
LISTING_FIELDS = (
    "id", "source_id", "external_id", "provider", "board",
    "title", "company", "description", "location", "employment_type",
    "work_mode", "posting_url", "apply_url", "published_at", "department",
)


def listing_hash(job):
    values = [job[field] for field in LISTING_FIELDS]
    return sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def current_listing(connection, user_id, listing_id):
    return connection.execute("""
        SELECT j.*, s.provider, s.board,
               COALESCE(NULLIF(j.employer_name, ''), s.company) AS company
        FROM job_listings j
        JOIN job_sources s ON s.id = j.source_id AND s.user_id = j.user_id
        WHERE j.user_id = ? AND j.id = ? AND j.is_open = 1 AND s.enabled = 1
          AND (s.provider != 'manual' OR s.board = 'web-imports')
    """, (user_id, listing_id)).fetchone()


def get_intelligence(connection, user_id, listing_id, description):
    job = current_listing(connection, user_id, listing_id)
    if not job or job["description"] != description:
        return None
    row = connection.execute("""
        SELECT payload FROM job_intelligence
        WHERE user_id = ? AND listing_id = ? AND listing_hash = ?
    """, (user_id, listing_id, listing_hash(job))).fetchone()
    return json.loads(row["payload"]) if row else None


def cached_analysis(path, user_id, content_hash, model):
    with connect(path) as connection:
        connection.execute("BEGIN")
        rows = connection.execute("""
            SELECT listing_id, listing_hash, payload FROM job_intelligence
            WHERE user_id = ? AND content_hash = ? AND model = ? AND status = 'verified'
        """, (user_id, content_hash, model)).fetchall()
        for row in rows:
            current = current_listing(connection, user_id, row["listing_id"])
            if current and listing_hash(current) == row["listing_hash"]:
                return json.loads(row["payload"])
    return None


def save_intelligence(path, user_id, job, result, model):
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = current_listing(connection, user_id, job["id"])
        if not row or listing_hash(row) != listing_hash(job):
            return False
        fingerprint = listing_hash(row)
        payload = json.dumps(result, ensure_ascii=False)
        # Schema has a 128 KiB bound. Refuse oversized derived data instead of
        # failing the otherwise successful job import or truncating evidence.
        if len(payload.encode("utf-8")) > 131072:
            return False
        previous = connection.execute("""
            SELECT listing_hash, content_hash, model, status FROM job_intelligence
            WHERE listing_id = ? AND user_id = ?
        """, (job["id"], user_id)).fetchone()
        if (previous and previous["status"] == "verified"
                and result["status"] != "verified"
                and previous["listing_hash"] == fingerprint
                and previous["content_hash"] == result["content_sha256"]
                and previous["model"] == model):
            # Preserve a usable prior result for the exact same source.
            return True

        written = connection.execute("""
            INSERT INTO job_intelligence
                (listing_id, user_id, listing_hash, content_hash, model, status, payload, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(listing_id) DO UPDATE SET
                listing_hash = excluded.listing_hash, content_hash = excluded.content_hash,
                model = excluded.model, status = excluded.status, payload = excluded.payload,
                created_at = excluded.created_at
            WHERE job_intelligence.user_id = excluded.user_id
        """, (
            job["id"], user_id, fingerprint, result["content_sha256"], model,
            result["status"], payload, result["retrieved_at"],
        ))
    return written.rowcount == 1
