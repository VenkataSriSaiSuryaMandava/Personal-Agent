"""Transactional storage for configured public job sources."""

import json
import time

from uuid import uuid4

from aegis.schemas.discovery import (
    JobSourceInput,
    MAX_REVISION,
    MAX_SOURCES,
)

from aegis.storage.database import (
    DATABASE_PATH,
    connect,
)


from aegis.services.discovery_capacity import (
    source_limit,
    cache_limit,
)


class SourceNotFound(Exception):
    pass


class SourceConflict(Exception):
    pass


def list_sources(user_id, path=DATABASE_PATH):
    with connect(path) as c:
        rows = c.execute("""
            SELECT
                id, provider, board, company,
                enabled, revision, created_at,
                updated_at, last_attempt_at,
                last_success_at, last_result
            FROM job_sources
            WHERE user_id = ?
                AND provider != 'manual' AND import_only = 0
            ORDER BY company COLLATE NOCASE, id
        """, (user_id,)).fetchall()

        return [dict(row) for row in rows]


def get_source(
    user_id, identifier, path=DATABASE_PATH,
):
    with connect(path) as c:
        row = c.execute("""
            SELECT
                id, provider, board, company,
                enabled, revision, created_at,
                updated_at, last_attempt_at,
                last_success_at, last_result
            FROM job_sources
            WHERE user_id = ? AND id = ?
                AND provider != 'manual' AND import_only = 0
        """, (user_id, identifier)).fetchone()

        if row is None:
            raise SourceNotFound()

        return dict(row)


def create_source(
    user_id, source, path=DATABASE_PATH,
):
    source = JobSourceInput.model_validate(
        source.model_dump()
    )

    marketplace_labels = {
        "jobicy": "Jobicy",
        "remoteok": "Remote OK",
        "wwr": "We Work Remotely",
    }

    if source.provider in marketplace_labels and (
        source.board != "remote"
        or source.company != marketplace_labels[source.provider]
    ):
        raise ValueError("Invalid marketplace identity")

    identifier = str(uuid4())
    now = int(time.time())

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        count = c.execute("""
            SELECT COUNT(*) FROM job_sources
            WHERE user_id = ?
                AND provider != 'manual'
        """, (user_id,)).fetchone()[0]

        existing = c.execute("""
            SELECT id, import_only, revision FROM job_sources
            WHERE user_id = ?
            AND provider = ?
            AND board = ?
        """, (
            user_id,
            source.provider,
            source.board,
        )).fetchone()

        if existing:
            if not existing["import_only"]:
                raise SourceConflict("Board already configured")
            check_revision(existing, existing["revision"])
            identifier = existing["id"]
            c.execute("""
                UPDATE job_sources SET import_only = 0, company = ?,
                    enabled = ?, revision = revision + 1,
                    updated_at = ?, last_success_at = NULL,
                    last_attempt_at = NULL, last_result = 'never'
                WHERE user_id = ? AND id = ?
            """, (source.company, int(source.enabled), now, user_id, identifier))
        elif count >= source_limit(user_id):
            raise SourceConflict("Source limit reached")
        else:
            c.execute("""
                INSERT INTO job_sources (
                    id, user_id, provider, board,
                    company, enabled,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                identifier,
                user_id,
                source.provider,
                source.board,
                source.company,
                int(source.enabled),
                now,
                now,
            ))

    return get_source(user_id, identifier, path)


def initialize_catalog_sources(user_id, entries, path=DATABASE_PATH):
    """Seed an empty discovery configuration without changing existing rows."""
    sources = [JobSourceInput.model_validate(item.model_dump()) for item in entries]
    if len(sources) > 3 or any(
        not source.enabled or source.provider not in {"greenhouse", "lever", "ashby"}
        for source in sources
    ):
        raise ValueError("Invalid initial discovery sources")
    now = int(time.time())
    added = 0
    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")
        existing = c.execute("""
            SELECT provider, board, import_only FROM job_sources
            WHERE user_id = ? AND provider != 'manual'
        """, (user_id,)).fetchall()
        if any(not row["import_only"] for row in existing):
            return 0
        known = {(row["provider"], row["board"]) for row in existing}
        for source in sources:
            key = (source.provider, source.board)
            if key in known or len(known) >= source_limit(user_id):
                continue
            c.execute("""
                INSERT INTO job_sources (
                    id, user_id, provider, board, company, enabled,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """, (str(uuid4()), user_id, source.provider, source.board,
                  source.company, now, now))
            known.add(key)
            added += 1
    return added


def check_revision(row, expected_revision):
    if (
        type(expected_revision) is not int
        or not 1 <= expected_revision < MAX_REVISION
        or row["revision"] != expected_revision
    ):
        raise SourceConflict("Source changed")


def update_source(
    user_id,
    identifier,
    source,
    expected_revision,
    path=DATABASE_PATH,
):
    source = JobSourceInput.model_validate(
        source.model_dump()
    )

    marketplace_labels = {
        "jobicy": "Jobicy",
        "remoteok": "Remote OK",
        "wwr": "We Work Remotely",
    }

    if source.provider in marketplace_labels and (
        source.board != "remote"
        or source.company != marketplace_labels[source.provider]
    ):
        raise ValueError("Invalid marketplace identity")

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        row = c.execute("""
            SELECT * FROM job_sources
            WHERE user_id = ? AND id = ? AND import_only = 0
        """, (user_id, identifier)).fetchone()

        if row is None:
            raise SourceNotFound()

        check_revision(row, expected_revision)

        if (
            row["provider"] != source.provider
            or row["board"] != source.board
        ):
            raise ValueError(
                "Provider and board cannot be changed"
            )

        if (
            row["company"] != source.company
            or row["enabled"] != int(source.enabled)
        ):
            c.execute("""
                UPDATE job_sources
                SET company = ?,
                    enabled = ?,
                    revision = revision + 1,
                    updated_at = ?
                WHERE user_id = ? AND id = ?
            """, (
                source.company,
                int(source.enabled),
                max(
                    int(time.time()),
                    row["updated_at"],
                ),
                user_id,
                identifier,
            ))

    return get_source(user_id, identifier, path)


def delete_source(
    user_id,
    identifier,
    expected_revision,
    path=DATABASE_PATH,
):
    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        row = c.execute("""
            SELECT revision FROM job_sources
            WHERE user_id = ? AND id = ?
                AND provider != 'manual' AND import_only = 0
        """, (user_id, identifier)).fetchone()

        if row is None:
            raise SourceNotFound()

        check_revision(row, expected_revision)

        c.execute("""
            DELETE FROM job_sources
            WHERE user_id = ? AND id = ?
        """, (user_id, identifier))

    return {"deleted": True}


class CacheLimitReached(Exception):
    pass


def cache_snapshot(
    user_id,
    source_id,
    expected_revision,
    listings,
    path=DATABASE_PATH,
):
    from aegis.schemas.discovery import (
        JobListing,
        MAX_LISTINGS_PER_SOURCE,
        MAX_CACHE_BYTES,
        CACHE_RETENTION,
    )
    from aegis.services.job_adapters import safe_link

    if len(listings) > MAX_LISTINGS_PER_SOURCE:
        raise CacheLimitReached()

    listings = [
        JobListing.model_validate(item.model_dump())
        for item in listings
    ]

    identifiers = {
        item.external_id for item in listings
    }

    if len(identifiers) != len(listings):
        raise ValueError("Duplicate listing identifiers")

    now = int(time.time())

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        source = c.execute("""
            SELECT * FROM job_sources
            WHERE user_id = ? AND id = ?
        """, (user_id, source_id)).fetchone()

        if source is None:
            raise SourceNotFound()

        check_revision(source, expected_revision)

        if source["import_only"] or source["provider"] == "manual":
            raise SourceConflict(
                "Manual imports cannot be refreshed"
            )

        if not source["enabled"]:
            raise SourceConflict("Source disabled")

        previous_success = source["last_success_at"]

        partial_feed = source["provider"] in {
            "smartrecruiters", "jobicy", "remoteok", "wwr",
        }

        if (
            partial_feed
            and previous_success is not None
            and now <= previous_success
        ):
            raise SourceConflict("Refresh clock has not advanced")

        now = max(now, previous_success or 0)

        for item in listings:
            if not safe_link(
                item.posting_url, source["provider"],
                source["board"], item.external_id,
            ):
                raise ValueError("Unsafe posting URL")

            if item.apply_url and not safe_link(
                item.apply_url, source["provider"],
                source["board"], item.external_id,
            ):
                raise ValueError("Unsafe application URL")

        if not partial_feed:
            c.execute("""
                UPDATE job_listings
                SET is_open = 0
                WHERE user_id = ? AND source_id = ?
            """, (user_id, source_id))

        for item in listings:
            c.execute("""
                INSERT INTO job_listings (
                    id, user_id, source_id, external_id,
                    title, location, department, description,
                    employment_type, work_mode,
                    posting_url, apply_url, published_at,
                    first_seen_at, last_seen_at, is_open,
                    employer_name
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, 1, ?
                )
                ON CONFLICT(
                    user_id, source_id, external_id
                ) DO UPDATE SET
                    title = excluded.title,
                    employer_name = excluded.employer_name,
                    location = excluded.location,
                    department = excluded.department,
                    description = excluded.description,
                    employment_type = excluded.employment_type,
                    work_mode = excluded.work_mode,
                    posting_url = excluded.posting_url,
                    apply_url = excluded.apply_url,
                    published_at = excluded.published_at,
                    last_seen_at = excluded.last_seen_at,
                    is_open = 1
            """, (
                str(uuid4()),
                user_id,
                source_id,
                item.external_id,
                item.title,
                item.location,
                item.department,
                item.description,
                item.employment_type,
                item.work_mode,
                item.posting_url,
                item.apply_url,
                item.published_at,
                now,
                now,
                item.employer_name,
            ))

        if partial_feed:
            # Unseen entries are not confirmed closed.
            # Expire old cached observations without touching
            # independently saved workspace applications.
            c.execute("""
                DELETE FROM job_listings
                WHERE user_id = ?
                    AND source_id = ?
                    AND last_seen_at < ?
            """, (
                user_id,
                source_id,
                now - CACHE_RETENTION,
            ))

            retained = c.execute("""
                SELECT COUNT(*) FROM job_listings
                WHERE user_id = ? AND source_id = ?
            """, (
                user_id,
                source_id,
            )).fetchone()[0]

            excess = max(
                0, retained - MAX_LISTINGS_PER_SOURCE,
            )

            if excess:
                c.execute("""
                    DELETE FROM job_listings
                    WHERE user_id = ?
                        AND source_id = ?
                        AND id IN (
                            SELECT id FROM job_listings
                            WHERE user_id = ?
                                AND source_id = ?
                                AND last_seen_at < ?
                            ORDER BY last_seen_at ASC, id ASC
                            LIMIT ?
                        )
                """, (
                    user_id,
                    source_id,
                    user_id,
                    source_id,
                    now,
                    excess,
                ))

                remaining = c.execute("""
                    SELECT COUNT(*) FROM job_listings
                    WHERE user_id = ? AND source_id = ?
                """, (
                    user_id,
                    source_id,
                )).fetchone()[0]

                if remaining > MAX_LISTINGS_PER_SOURCE:
                    raise CacheLimitReached()

        # Expire closed cache entries.
        # Saved workspace applications are independent.
        c.execute("""
            DELETE FROM job_listings
            WHERE user_id = ?
            AND is_open = 0
            AND last_seen_at < ?
            AND source_id NOT IN (
                SELECT id FROM job_sources
                WHERE provider = 'manual'
            )
        """, (
            user_id,
            now - CACHE_RETENTION,
        ))

        size = listing_storage_bytes(c, user_id)

        if size > cache_limit(user_id):
            raise CacheLimitReached()

        c.execute("""
            UPDATE job_sources
            SET last_attempt_at = ?,
                last_success_at = ?,
                last_result = 'success'
            WHERE user_id = ? AND id = ?
        """, (
            now, now, user_id, source_id,
        ))

    return {
        "result": "success",
        "count": len(listings),
        "refreshed_at": now,
    }


def record_refresh_failure(
    user_id,
    source_id,
    expected_revision,
    result,
    path=DATABASE_PATH,
):
    if result not in {"failed", "limited"}:
        raise ValueError("Invalid refresh result")

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        row = c.execute("""
            SELECT revision, enabled, last_attempt_at
            FROM job_sources
            WHERE user_id = ? AND id = ?
                AND provider != 'manual'
        """, (user_id, source_id)).fetchone()

        if row is None:
            raise SourceNotFound()

        check_revision(row, expected_revision)

        if not row["enabled"]:
            raise SourceConflict("Source disabled")

        now = max(
            int(time.time()),
            row["last_attempt_at"] or 0,
        )

        c.execute("""
            UPDATE job_sources
            SET last_attempt_at = ?,
                last_result = ?
            WHERE user_id = ? AND id = ?
        """, (
            now, result, user_id, source_id,
        ))


def list_jobs(
    user_id,
    path=DATABASE_PATH,
    *,
    query="",
    provider=None,
    location="",
    freshness="all",
    role="",
    company="",
    experience="all",
    us_only=False,
    work_mode="all",
    employment_type="all",
    posted="all",
    sponsorship="all",
    salary_min=0,
    salary_max=0,
    industry="",
    limit=50,
    offset=0,
    resume_candidate=None,
):
    from aegis.schemas.discovery import CACHE_TTL
    from aegis.services.job_import import recognized_identity

    def grouping_key(url, provider, board, external_id):
        identity = recognized_identity(url)

        if identity is not None and (
            provider == "manual"
            or identity == (provider, board, external_id)
        ):
            return json.dumps(
                ["identity", *identity],
                separators=(",", ":"),
            )

        return json.dumps(
            ["url", url],
            separators=(",", ":"),
        )

    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid limit")

    if (
        type(offset) is not int
        or not 0 <= offset <= 1000000
    ):
        raise ValueError("Invalid offset")

    if (
        not isinstance(query, str)
        or len(query) > 200
    ):
        raise ValueError("Invalid query")

    if provider not in (
        None, "greenhouse", "lever", "ashby", "smartrecruiters",
        "jobicy", "remoteok", "wwr", "manual",
    ):
        raise ValueError("Invalid provider")

    if (
        not isinstance(location, str)
        or len(location) > 200
    ):
        raise ValueError("Invalid location")

    if freshness not in {"all", "fresh", "stale"}:
        raise ValueError("Invalid freshness")

    from aegis.services.job_search_filters import (
        us_eligible,
        experience_matches,
        EXPERIENCE_FILTERS,
    )

    for value in (role, company):
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError("Invalid filter")

    if experience not in EXPERIENCE_FILTERS:
        raise ValueError("Invalid experience filter")

    if type(us_only) is not bool:
        raise ValueError("Invalid geographic filter")

    role = role.strip().lower()
    company = company.strip().lower()

    from aegis.services.job_search_filters import (
        WORK_MODE_FILTERS,
        EMPLOYMENT_FILTERS,
        POSTED_FILTERS,
        employment_matches,
        posted_matches,
        SPONSORSHIP_FILTERS,
        evidence_matches,
    )

    if work_mode not in WORK_MODE_FILTERS:
        raise ValueError("Invalid work arrangement")

    if employment_type not in EMPLOYMENT_FILTERS:
        raise ValueError("Invalid employment type")

    if sponsorship not in SPONSORSHIP_FILTERS:
        raise ValueError("Invalid sponsorship filter")

    for value in (salary_min, salary_max):
        if type(value) is not int or not 0 <= value <= 10000000:
            raise ValueError("Invalid salary filter")

    if salary_max and salary_min > salary_max:
        raise ValueError("Invalid salary range")

    if not isinstance(industry, str) or len(industry) > 100:
        raise ValueError("Invalid industry filter")

    if posted not in POSTED_FILTERS:
        raise ValueError("Invalid posted filter")

    terms = list(dict.fromkeys(query.lower().split()))
    query = json.dumps(terms)
    location = location.strip().lower()

    now = int(time.time())

    with connect(path) as c:
        c.create_function(
            "aegis_job_group",
            4,
            grouping_key,
            deterministic=True,
        )

        c.create_function(
            "aegis_us_eligible", 1,
            us_eligible, deterministic=True,
        )
        c.create_function(
            "aegis_experience_matches", 2,
            experience_matches, deterministic=True,
        )

        c.create_function(
            "aegis_employment_matches",
            2,
            employment_matches,
            deterministic=True,
        )

        c.create_function(
            "aegis_posted_matches",
            3,
            posted_matches,
            deterministic=True,
        )

        c.create_function(
            "aegis_evidence_matches",
            5,
            evidence_matches,
            deterministic=True,
        )

        c.create_function(
            "aegis_resume_candidate", 4,
            resume_candidate or (lambda *_: True),
            deterministic=True,
        )
        resume_search = resume_candidate is not None

        c.execute("BEGIN")

        rows = c.execute("""
            WITH candidates AS (
            SELECT
                j.id, j.source_id, j.external_id,
                j.title, j.location, j.department,
                CASE WHEN ? THEN j.description END AS description,
                j.employment_type, j.work_mode,
                j.posting_url, j.apply_url,
                j.published_at, j.first_seen_at,
                j.last_seen_at,
                COALESCE(
                    NULLIF(j.employer_name, ''), s.company
                ) AS company,
                s.company AS source_company,
                s.provider, s.board,
                (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) AS last_success_at, s.last_result,
                a.application_id,
                CASE
                    WHEN (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) IS NULL
                        OR (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) <= ?
                        OR (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) > ?
                        OR (
                            s.provider IN (
                                'smartrecruiters', 'jobicy',
                                'remoteok', 'wwr'
                            )
                            AND j.last_seen_at < (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END)
                        )
                    THEN 1 ELSE 0
                END AS rank_stale,
                CASE
                    WHEN length(trim(j.description)) > 0
                    THEN 1 ELSE 0
                END AS rank_description
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            LEFT JOIN job_application_links a
                ON a.user_id = j.user_id
                AND a.provider = s.provider
                AND a.board = s.board
                AND a.external_id = j.external_id
            WHERE j.user_id = ?
                AND j.is_open = 1
                AND s.enabled = 1
                AND (
                    ? = 0 OR aegis_us_eligible(j.location)
                    OR (? = 0 AND (s.provider = 'manual' OR s.import_only = 1))
                )
                AND (NOT ? OR aegis_resume_candidate(
                    j.title, j.description, j.work_mode, j.employment_type
                ))
                AND (? = '' OR instr(lower(j.title), ?) > 0)
                AND (
                    ? = '' OR instr(lower(COALESCE(
                        NULLIF(j.employer_name, ''), s.company
                    )), ?) > 0
                )
                AND aegis_experience_matches(j.description, ?)
                AND (
                    ? = 'all' OR j.work_mode = ?
                )
                AND aegis_employment_matches(
                    j.employment_type, ?
                )
                AND aegis_posted_matches(
                    j.published_at, ?, ?
                )
                AND aegis_evidence_matches(
                    j.description, ?, ?, ?, ?
                )
                AND (? IS NULL OR s.provider = ?)
                AND (
                    ? = ''
                    OR instr(lower(j.location), ?) > 0
                )
                AND (
                    ? = 'all'
                    OR (
                        ? = 'fresh'
                        AND (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) IS NOT NULL
                        AND (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) > ?
                        AND (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) <= ?
                        AND (
                            s.provider NOT IN ('smartrecruiters', 'jobicy', 'remoteok', 'wwr')
                            OR j.last_seen_at >= (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END)
                        )
                    )
                    OR (
                        ? = 'stale'
                        AND (
                            (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) IS NULL
                            OR (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) <= ?
                            OR (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END) > ?
                            OR (
                                s.provider IN ('smartrecruiters', 'jobicy', 'remoteok', 'wwr')
                                AND j.last_seen_at < (CASE WHEN s.import_only = 1 THEN j.last_seen_at ELSE s.last_success_at END)
                            )
                        )
                    )
                )
                AND NOT EXISTS (
                    SELECT 1 FROM json_each(?) term
                    WHERE instr(lower(j.title), term.value) = 0
                    AND instr(lower(s.company), term.value) = 0
                    AND instr(lower(j.employer_name), term.value) = 0
                    AND instr(lower(j.location), term.value) = 0
                    AND instr(lower(j.department), term.value) = 0
                    AND instr(lower(j.description), term.value) = 0
                )
            ),
            url_groups AS (
                SELECT
                    posting_url,
                    CASE
                        WHEN COUNT(DISTINCT aegis_job_group(
                            posting_url, provider,
                            board, external_id
                        )) = 1
                        THEN MIN(aegis_job_group(
                            posting_url, provider,
                            board, external_id
                        ))
                        ELSE json_array('url', posting_url)
                    END AS group_key
                FROM candidates
                GROUP BY posting_url
            ),
            grouped AS (
                SELECT candidates.*, url_groups.group_key
                FROM candidates
                JOIN url_groups USING (posting_url)
            ),
            all_associations AS (
                SELECT
                    j.posting_url,
                    aegis_job_group(
                        j.posting_url, s.provider,
                        s.board, j.external_id
                    ) AS identity_key,
                    a.application_id
                FROM job_listings j
                JOIN job_sources s
                    ON s.id = j.source_id
                    AND s.user_id = j.user_id
                JOIN job_application_links a
                    ON a.user_id = j.user_id
                    AND a.provider = s.provider
                    AND a.board = s.board
                    AND a.external_id = j.external_id
                WHERE j.user_id = ?
                    AND j.is_open = 1
                    AND s.enabled = 1

                UNION

                SELECT
                    a.posting_url,
                    aegis_job_group(
                        a.posting_url, a.provider,
                        a.board, a.external_id
                    ) AS identity_key,
                    a.application_id
                FROM job_application_links a
                WHERE a.user_id = ?
                    AND a.posting_url != ''
            ),
            conflicts AS (
                SELECT
                    g.group_key,
                    COUNT(DISTINCT a.application_id)
                        AS application_count
                FROM (
                    SELECT DISTINCT group_key, posting_url
                    FROM grouped
                ) g
                LEFT JOIN all_associations a
                    ON a.identity_key = g.group_key
                    OR a.posting_url = g.posting_url
                GROUP BY g.group_key
            ),
            classified AS (
                SELECT grouped.*, conflicts.application_count,
                    CASE
                        WHEN conflicts.application_count > 1
                        THEN json_array(
                            grouped.group_key,
                            grouped.id
                        )
                        ELSE grouped.group_key
                    END AS display_group,
                    CASE
                        WHEN conflicts.application_count > 1
                        THEN 1 ELSE 0
                    END AS association_conflict
                FROM grouped
                JOIN conflicts USING (group_key)
            ),
            ranked AS (
                SELECT classified.*,
                    ROW_NUMBER() OVER (
                        PARTITION BY display_group
                        ORDER BY
                            CASE
                                WHEN application_id IS NOT NULL
                                THEN 0 ELSE 1
                            END,
                            rank_description DESC,
                            CASE WHEN provider = 'manual'
                                THEN 0 ELSE 1 END,
                            rank_stale ASC,
                            last_seen_at DESC,
                            id DESC
                    ) AS duplicate_rank,
                    COUNT(*) OVER (
                        PARTITION BY display_group
                    ) AS matching_source_count
                FROM classified
            )
            SELECT *
            FROM ranked
            WHERE duplicate_rank = 1 AND (NOT ? OR application_count = 0)
            ORDER BY
                COALESCE(
                    published_at, first_seen_at
                ) DESC,
                id DESC
            LIMIT ? OFFSET ?
        """, (
            resume_search, now - CACHE_TTL, now,
            user_id,
            int(us_only), resume_search, resume_search,
            role, role,
            company, company,
            experience,
            work_mode, work_mode,
            employment_type,
            posted, now,
            sponsorship, salary_min, salary_max, industry,
            provider, provider,
            location, location,
            freshness,
            freshness, now - CACHE_TTL, now,
            freshness, now - CACHE_TTL, now,
            query,
            user_id,
            user_id,
            resume_search, limit + 1, offset,
        )).fetchall()

    jobs = []

    for row in rows[:limit]:
        item = dict(row)

        item.pop("group_key")
        item.pop("display_group")
        item.pop("duplicate_rank")
        item.pop("application_count")
        if not resume_search:
            item.pop("description")

        item["association_conflict"] = bool(
            item["association_conflict"]
        )
        item.pop("rank_stale")
        item.pop("rank_description")

        item["stale"] = (
            (
                item["provider"] in {"smartrecruiters", "jobicy", "remoteok", "wwr"}
                and item["last_success_at"] is not None
                and item["last_seen_at"] < item["last_success_at"]
            )
            or item["last_success_at"] is None
            or not 0 <= now - item["last_success_at"] < CACHE_TTL
        )

        jobs.append(item)

    return {
        "jobs": jobs,
        "next_offset": (
            offset + limit
            if len(rows) > limit
            else None
        ),
    }


def get_job(user_id, identifier, path=DATABASE_PATH):
    from aegis.schemas.discovery import CACHE_TTL

    from aegis.services.job_adapters import safe_link
    from aegis.services.job_import import (
        recognized_identity,
        validate_manual_reference,
    )

    with connect(path) as c:
        c.execute("BEGIN")

        row = c.execute("""
            SELECT
                j.*,
                COALESCE(
                    NULLIF(j.employer_name, ''), s.company
                ) AS company,
                s.company AS source_company,
                s.provider, s.board, s.import_only,
                CASE WHEN s.import_only = 1 THEN j.last_seen_at
                    ELSE s.last_success_at END AS last_success_at, s.last_result,
                a.application_id
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            LEFT JOIN job_application_links a
                ON a.user_id = j.user_id
                AND a.provider = s.provider
                AND a.board = s.board
                AND a.external_id = j.external_id
            WHERE j.user_id = ? AND j.id = ?
                AND s.enabled = 1
                AND j.is_open = 1
        """, (user_id, identifier)).fetchone()

        if row is None:
            raise SourceNotFound()

        from aegis.storage.job_intelligence import get_intelligence
        intelligence = get_intelligence(c, user_id, identifier, row["description"])

        related = c.execute("""
            SELECT
                s.provider, s.board,
                j.external_id, j.posting_url,
                j.last_seen_at,
                j.id AS listing_id
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            WHERE j.user_id = ?
                AND j.posting_url = ?
                AND j.is_open = 1
                AND s.enabled = 1
            ORDER BY j.last_seen_at DESC, j.id DESC
            LIMIT 101
        """, (
            user_id, row["posting_url"],
        )).fetchall()

        related_by_identity = {
            (
                item["provider"],
                item["board"],
                item["external_id"],
            ): item
            for item in related
        }

        identity = recognized_identity(row["posting_url"])

        if identity is not None and (
            row["provider"] == "manual"
            or identity == (
                row["provider"],
                row["board"],
                row["external_id"],
            )
        ):
            alternate_rows = c.execute("""
                SELECT
                    s.provider, s.board,
                    j.external_id, j.posting_url,
                    j.last_seen_at,
                    j.id AS listing_id
                FROM job_listings j
                JOIN job_sources s
                    ON s.id = j.source_id
                    AND s.user_id = j.user_id
                WHERE j.user_id = ?
                    AND j.is_open = 1
                    AND s.enabled = 1
                    AND (
                        s.provider = 'manual'
                        OR (
                            s.provider = ?
                            AND s.board = ?
                            AND j.external_id = ?
                        )
                    )
                LIMIT 301
            """, (user_id, *identity)).fetchall()

            if len(alternate_rows) <= 300:
                for item in alternate_rows:
                    if item["provider"] == "manual":
                        if recognized_identity(
                            item["posting_url"]
                        ) != identity:
                            continue

                        try:
                            validate_manual_reference(
                                item["posting_url"]
                            )
                        except ValueError:
                            continue

                    elif (
                        recognized_identity(
                            item["posting_url"]
                        ) != identity
                        or not safe_link(
                            item["posting_url"],
                            item["provider"],
                            item["board"],
                            item["external_id"],
                        )
                    ):
                        continue

                    key = (
                        item["provider"],
                        item["board"],
                        item["external_id"],
                    )

                    related_by_identity[key] = item

        related = list(related_by_identity.values())

        saved = []

        if row["application_id"] is not None:
            saved = c.execute("""
                SELECT provider, board, external_id,
                       posting_url, created_at
                FROM job_application_links
                WHERE user_id = ?
                    AND application_id = ?
                ORDER BY created_at, provider, board,
                         external_id
                LIMIT 101
            """, (
                user_id, row["application_id"],
            )).fetchall()

        reference_rows = {}
        application_ids = set()

        historical = c.execute("""
            SELECT provider, board, external_id,
                   application_id, posting_url
            FROM job_application_links
            WHERE user_id = ?
                AND (
                    posting_url = ?
                    OR provider = 'manual'
                    OR (
                        provider = ?
                        AND board = ?
                        AND external_id = ?
                    )
                )
            LIMIT 1001
        """, (
            user_id,
            row["posting_url"],
            *(identity or (None, None, None)),
        )).fetchall()

        historical_limit = len(historical) > 1000

        for item in historical[:1000]:
            key = (
                item["provider"],
                item["board"],
                item["external_id"],
            )

            if (
                item["posting_url"] == row["posting_url"]
                or (
                    identity is not None
                    and (
                        key == identity
                        or (
                            item["provider"] == "manual"
                            and recognized_identity(
                                item["posting_url"]
                            ) == identity
                        )
                    )
                )
            ):
                application_ids.add(item["application_id"])

        identities = {
            (
                item["provider"],
                item["board"],
                item["external_id"],
            )
            for item in related
        }

        identities.add((
            row["provider"],
            row["board"],
            row["external_id"],
        ))

        for identity_key in sorted(identities):
            associated = c.execute("""
                SELECT application_id
                FROM job_application_links
                WHERE user_id = ?
                    AND provider = ?
                    AND board = ?
                    AND external_id = ?
            """, (user_id, *identity_key)).fetchone()

            if associated is not None:
                application_ids.add(
                    associated["application_id"]
                )

            references = c.execute("""
                SELECT original_url, created_at
                FROM job_import_references
                WHERE user_id = ?
                    AND provider = ?
                    AND board = ?
                    AND external_id = ?
                ORDER BY created_at, original_url
                LIMIT 25
            """, (user_id, *identity_key)).fetchall()

            for reference in references:
                url = reference["original_url"]

                if (
                    url not in reference_rows
                    or reference["created_at"] <
                        reference_rows[url]["created_at"]
                ):
                    reference_rows[url] = dict(reference)

        imported_references = sorted(
            reference_rows.values(),
            key=lambda item: (
                item["created_at"],
                item["original_url"],
            ),
        )

    result = dict(row)

    if intelligence is not None:
        from aegis.services.public_job_intelligence import assessment_text
        result["intelligence"] = intelligence
        result["assessment_description"] = assessment_text(result["description"], intelligence)

    result["association_conflict"] = (
        historical_limit or len(application_ids) > 1
    )

    result["imported_references"] = (
        imported_references[:50]
    )

    result["imported_references_truncated"] = (
        len(imported_references) > 50
    )

    sources = {}

    for candidate in related[:100]:
        item = dict(candidate)

        if item["provider"] == "manual":
            from aegis.services.job_import import (
                validate_manual_reference,
            )

            try:
                posting = validate_manual_reference(
                    item["posting_url"]
                )
            except ValueError:
                continue

            item["posting_url"] = posting
            item["saved"] = False

            sources[(
                item["provider"],
                item["board"],
                item["external_id"],
            )] = item
            continue

        posting = safe_link(
            item["posting_url"],
            item["provider"],
            item["board"],
            item["external_id"],
        )

        if not posting:
            continue

        item["posting_url"] = posting
        item["saved"] = False

        key = (
            item["provider"],
            item["board"],
            item["external_id"],
        )

        sources[key] = item

    for candidate in saved[:100]:
        item = dict(candidate)

        if item["provider"] == "manual":
            from aegis.services.job_import import (
                validate_manual_reference,
            )

            try:
                posting = validate_manual_reference(
                    item["posting_url"]
                )
            except ValueError:
                posting = ""
        else:
            posting = safe_link(
                item["posting_url"],
                item["provider"],
                item["board"],
                item["external_id"],
            )

        key = (
            item["provider"],
            item["board"],
            item["external_id"],
        )

        if key in sources:
            sources[key]["saved"] = True
            sources[key]["saved_posting_url"] = posting
        else:
            sources[key] = {
                "provider": item["provider"],
                "board": item["board"],
                "external_id": item["external_id"],
                "posting_url": posting,
                "saved": True,
                "saved_posting_url": posting,
                "last_seen_at": None,
            }

    result["related_sources"] = list(
        sources.values()
    )[:50]

    result["related_sources_truncated"] = (
        len(related) > 100
        or len(saved) > 100
        or len(sources) > 50
    )
    result.pop("user_id")

    result["import_origin"] = (
        "web"
        if result["provider"] == "manual"
        and result["board"] == "web-imports"
        else "manual"
        if result["provider"] == "manual"
        else "provider"
    )

    if (
        result["provider"] == "manual"
        and result["board"] == "imports"
    ):
        from aegis.services.job_import import (
            manual_edit_token,
        )

        result["edit_token"] = manual_edit_token(result)

    result["stale"] = (
        (
            result["provider"] in {"smartrecruiters", "jobicy", "remoteok", "wwr"}
            and result["last_success_at"] is not None
            and result["last_seen_at"] < result["last_success_at"]
        )
        or result["last_success_at"] is None
        or not 0 <= (
            int(time.time()) - result["last_success_at"]
        ) < CACHE_TTL
    )

    return result


def save_job(user_id, identifier, path=DATABASE_PATH):
    from aegis.schemas.workspaces import (
        WorkspaceRecord,
        validate_record,
    )
    from aegis.services.job_adapters import safe_link
    from aegis.services.job_import import (
        matching_import_rows,
        recognize_job_url,
        recognized_identity,
    )

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        job = c.execute("""
            SELECT
                j.*,
                s.provider, s.board,
                COALESCE(
                    NULLIF(j.employer_name, ''), s.company
                ) AS company
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            WHERE j.user_id = ?
                AND j.id = ?
                AND j.is_open = 1
                AND s.enabled = 1
        """, (user_id, identifier)).fetchone()

        if job is None:
            raise SourceNotFound()

        existing = c.execute("""
            SELECT application_id
            FROM job_application_links
            WHERE user_id = ?
                AND provider = ?
                AND board = ?
                AND external_id = ?
        """, (
            user_id,
            job["provider"],
            job["board"],
            job["external_id"],
        )).fetchone()

        identity_match = (
            existing["application_id"] if existing else None
        )

        if job["provider"] == "manual":
            from aegis.services.job_import import (
                validate_manual_reference,
            )

            url = validate_manual_reference(
                job["posting_url"]
            )
        else:
            url = safe_link(
                job["posting_url"],
                job["provider"],
                job["board"],
                job["external_id"],
            )

        if not url:
            raise ValueError("Unsafe posting URL")

        # Resolve only exact posting URLs. Never merge
        # independently created application records.
        existing_rows = c.execute("""
            SELECT id FROM workspace_records
            WHERE user_id = ?
                AND workspace = 'jobs'
                AND json_extract(payload, '$.reference') = ?
            UNION
            SELECT application_id AS id
            FROM job_application_links
            WHERE user_id = ? AND posting_url = ?
            LIMIT 2
        """, (
            user_id, url, user_id, url,
        )).fetchall()

        application_ids = {
            row["id"] for row in existing_rows
        }

        if identity_match is not None:
            application_ids.add(identity_match)

        # Include existing identity links for other cached
        # listings sharing this exact posting URL.
        linked_rows = c.execute("""
            SELECT DISTINCT a.application_id
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            JOIN job_application_links a
                ON a.user_id = j.user_id
                AND a.provider = s.provider
                AND a.board = s.board
                AND a.external_id = j.external_id
            WHERE j.user_id = ?
                AND j.posting_url = ?
                AND j.is_open = 1
                AND s.enabled = 1
            LIMIT 2
        """, (user_id, url)).fetchall()

        application_ids.update(
            row["application_id"] for row in linked_rows
        )

        target = recognize_job_url(url)

        candidates = matching_import_rows(
            c, user_id, target,
        )

        identity = recognized_identity(url)

        matched_identities = {
            (
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
            )
            for candidate in candidates
        }

        matched_identities.add((
            job["provider"],
            job["board"],
            job["external_id"],
        ))

        application_ids.update(
            candidate["application_id"]
            for candidate in candidates
            if candidate["application_id"] is not None
        )

        # Retain associations when the original listing
        # or configured source is no longer cached.
        historical = c.execute("""
            SELECT
                provider, board, external_id,
                application_id, posting_url
            FROM job_application_links
            WHERE user_id = ?
                AND (
                    posting_url = ?
                    OR provider = 'manual'
                    OR (
                        provider = ?
                        AND board = ?
                        AND external_id = ?
                    )
                )
            LIMIT 1001
        """, (
            user_id, url,
            target.provider,
            target.board,
            target.external_id,
        )).fetchall()

        if len(historical) > 1000:
            raise SourceConflict(
                "Application reconciliation limit reached"
            )

        for candidate in historical:
            key = (
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
            )

            same_identity = (
                identity is not None
                and (
                    key == identity
                    or (
                        candidate["provider"] == "manual"
                        and recognized_identity(
                            candidate["posting_url"]
                        ) == identity
                    )
                )
            )

            if (
                key in matched_identities
                or candidate["posting_url"] == url
                or same_identity
            ):
                application_ids.add(
                    candidate["application_id"]
                )
                matched_identities.add(key)

        # Include explicitly submitted alternate references.
        references = c.execute("""
            SELECT DISTINCT a.application_id
            FROM job_import_references r
            JOIN job_application_links a
                ON a.user_id = r.user_id
                AND a.provider = r.provider
                AND a.board = r.board
                AND a.external_id = r.external_id
            WHERE r.user_id = ?
                AND r.original_url = ?
            LIMIT 2
        """, (user_id, url)).fetchall()

        application_ids.update(
            reference["application_id"]
            for reference in references
        )

        if len(application_ids) > 1:
            raise SourceConflict(
                "Conflicting existing applications"
            )

        existing = bool(application_ids)

        application_id = (
            next(iter(application_ids))
            if existing else str(uuid4())
        )

        now = int(time.time())

        if not existing:
            notes = (
                (
                    "Retrieved from public job webpage"
                    if job["provider"] == "manual"
                    and job["board"] == "web-imports"
                    else "User-provided job information"
                    if job["provider"] == "manual"
                    else "Discovered via " + job["provider"]
                )
                + "\nLocation: " + job["location"]
                + "\n\n" + job["description"]
            )[:8000]

            record = validate_record(
                "jobs",
                WorkspaceRecord(
                    title=job["title"],
                    detail=job["company"],
                    status="saved",
                    reference=url,
                    notes=notes,
                ),
            )

            c.execute("""
                INSERT INTO workspace_records (
                    id, user_id, workspace,
                    payload, revision,
                    created_at, updated_at
                )
                VALUES (?, ?, 'jobs', ?, 1, ?, ?)
            """, (
                application_id,
                user_id,
                record.model_dump_json(),
                now,
                now,
            ))

        # Preserve each currently known, enabled source
        # sharing the exact validated posting URL.
        related = c.execute("""
            SELECT
                s.provider, s.board, j.external_id,
                j.posting_url
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            WHERE j.user_id = ?
                AND j.posting_url = ?
                AND j.is_open = 1
                AND s.enabled = 1
        """, (user_id, url)).fetchall()

        related_by_identity = {
            (
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
            ): candidate
            for candidate in related
        }

        for candidate in candidates:
            key = (
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
            )

            related_by_identity[key] = candidate

        for candidate in related_by_identity.values():
            if candidate["provider"] == "manual":
                from aegis.services.job_import import (
                    validate_manual_reference,
                )

                posting = validate_manual_reference(
                    candidate["posting_url"]
                )
            else:
                posting = safe_link(
                    candidate["posting_url"],
                    candidate["provider"],
                    candidate["board"],
                    candidate["external_id"],
                )

            if not posting:
                continue

            key = (
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
            )

            if (
                posting != url
                and key not in matched_identities
            ):
                continue

            linked = c.execute("""
                SELECT application_id, posting_url
                FROM job_application_links
                WHERE user_id = ?
                    AND provider = ?
                    AND board = ?
                    AND external_id = ?
            """, (
                user_id,
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
            )).fetchone()

            if linked is not None:
                if linked["application_id"] != application_id:
                    raise SourceConflict(
                        "Conflicting existing applications"
                    )

                # Backfill missing legacy provenance only.
                # Never overwrite previously saved URLs.
                if not linked["posting_url"]:
                    c.execute("""
                        UPDATE job_application_links
                        SET posting_url = ?
                        WHERE user_id = ?
                            AND provider = ?
                            AND board = ?
                            AND external_id = ?
                    """, (
                        posting, user_id,
                        candidate["provider"],
                        candidate["board"],
                        candidate["external_id"],
                    ))

                continue

            c.execute("""
                INSERT INTO job_application_links (
                    user_id, application_id,
                    provider, board,
                    external_id, created_at, posting_url
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                application_id,
                candidate["provider"],
                candidate["board"],
                candidate["external_id"],
                now,
                posting,
            ))

        return {
            "application_id": application_id,
            "created": not existing,
        }

def listing_storage_bytes(connection, user_id):
    return connection.execute("""
            SELECT COALESCE(SUM(
                length(CAST(id AS BLOB)) +
                length(CAST(source_id AS BLOB)) +
                length(CAST(external_id AS BLOB)) +
                length(CAST(title AS BLOB)) +
                length(CAST(employer_name AS BLOB)) +
                length(CAST(location AS BLOB)) +
                length(CAST(department AS BLOB)) +
                length(CAST(description AS BLOB)) +
                length(CAST(employment_type AS BLOB)) +
                length(CAST(work_mode AS BLOB)) +
                length(CAST(posting_url AS BLOB)) +
                length(CAST(apply_url AS BLOB)) + 128
            ), 0)
            FROM job_listings
            WHERE user_id = ?
        """, (user_id,)).fetchone()[0]
