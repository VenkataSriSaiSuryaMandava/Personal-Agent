"""Transactional registration of discovered public boards."""

import time
from uuid import uuid4

from aegis.services.discovery_capacity import (
    private_owner,
    source_limit,
)
from aegis.services.source_discovery import (
    discover_sources,
    prepare_source,
)
from aegis.storage.database import connect


MAX_REGISTRATION_BATCH = 50


def register_sources(
    user_id,
    urls,
    path,
    *,
    check_permission,
):
    check_permission()

    if not private_owner(user_id):
        raise PermissionError("Owner access required")

    discovered = discover_sources(urls)

    candidates = [
        prepare_source(row)
        for row in discovered["sources"]
    ]

    if len(candidates) > MAX_REGISTRATION_BATCH:
        raise ValueError("Registration batch exceeds limit")

    check_permission()

    now = int(time.time())

    result = {
        "registered": [],
        "existing": 0,
        "disabled": 0,
        "import_only": 0,
        "capacity_limited": 0,
    }

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        count = connection.execute("""
            SELECT COUNT(*) FROM job_sources
            WHERE user_id = ? AND provider != 'manual'
        """, (user_id,)).fetchone()[0]

        for candidate in candidates:
            existing = connection.execute("""
                SELECT id, enabled, import_only
                FROM job_sources
                WHERE user_id = ?
                  AND provider = ?
                  AND (
                    CASE WHEN provider = 'ashby'
                    THEN lower(board) ELSE board END
                  ) = ?
            """, (
                user_id,
                candidate.provider,
                candidate.board,
            )).fetchone()

            if existing is not None:
                result["existing"] += 1

                if not existing["enabled"]:
                    result["disabled"] += 1

                if existing["import_only"]:
                    result["import_only"] += 1

                continue

            if count >= source_limit(user_id):
                result["capacity_limited"] += 1
                continue

            identifier = str(uuid4())

            connection.execute("""
                INSERT INTO job_sources (
                    id, user_id, provider, board,
                    company, enabled, import_only,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 1, 0, ?, ?)
            """, (
                identifier,
                user_id,
                candidate.provider,
                candidate.board,
                candidate.company,
                now,
                now,
            ))

            count += 1

            result["registered"].append({
                "id": identifier,
                "provider": candidate.provider,
                "board": candidate.board,
                "identity_verified": False,
            })

    return result
