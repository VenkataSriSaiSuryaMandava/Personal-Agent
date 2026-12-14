"""Recognize supported posting URLs without network access."""

import re
import unicodedata

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ImportTarget:
    original_url: str
    provider: str | None = None
    board: str | None = None
    external_id: str | None = None

    @property
    def supported(self):
        return self.provider is not None


BOARD = r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
UUID = (
    r"[0-9a-fA-F]{8}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{12}"
)


def recognize_job_url(value):
    """Return a provider identity or a manual-import target.

    Recognition does not confirm that a posting exists.
    Never use original_url as an HTTP fetch destination.
    """

    if not isinstance(value, str):
        raise ValueError("Invalid job URL")

    if not value or len(value) > 2000:
        raise ValueError("Invalid job URL length")

    if any(
        char.isspace()
        or char == chr(92)
        or unicodedata.category(char) in {"Cc", "Cf"}
        for char in value
    ):
        raise ValueError("Invalid job URL characters")

    parsed = urlsplit(value)

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.fragment
        or parsed.netloc.lower() != parsed.hostname
        or not re.fullmatch(
            r"[a-z0-9.-]+", parsed.hostname
        )
    ):
        raise ValueError("HTTPS posting URL required")

    host = parsed.hostname
    route = parsed.path

    provider = None
    match = None

    if host in {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
    }:
        provider = "greenhouse"
        match = re.fullmatch(
            rf"/({BOARD})/jobs/([0-9]{{1,20}})/?",
            route,
        )

    elif host == "jobs.lever.co":
        provider = "lever"
        match = re.fullmatch(
            rf"/({BOARD})/({UUID})(?:/apply)?/?",
            route,
        )

    elif host == "jobs.ashbyhq.com":
        provider = "ashby"
        match = re.fullmatch(
            rf"/({BOARD})/({UUID})(?:/application)?/?",
            route,
        )

    if match is not None:
        board, external_id = match.groups()
        if provider == "ashby":
            board = board.lower()

        return ImportTarget(
            original_url=value,
            provider=provider,
            board=board,
            external_id=external_id,
        )

    # Unsupported URLs are references only.
    # No arbitrary website retrieval is authorized.
    return ImportTarget(original_url=value)


def recognized_identity(value):
    """Recognized URL identity, without retrieval or verification."""
    try:
        target = recognize_job_url(value)
    except ValueError:
        return None

    if not target.supported:
        return None

    return (
        target.provider,
        target.board,
        target.external_id,
    )


def amazon_posting_id(value):
    """Recognize an official Amazon posting alias for cache lookup."""
    try:
        parsed = urlsplit(recognize_job_url(value).original_url)
    except ValueError:
        return None
    if parsed.hostname not in {"amazon.jobs", "www.amazon.jobs"}:
        return None
    match = re.fullmatch(
        r"/[a-z]{2}(?:-[A-Za-z]{2})?/jobs/([0-9]{1,20})(?:/[A-Za-z0-9_-]+)?/?",
        parsed.path,
    )
    return match[1] if match else None


def matching_import_rows(connection, user_id, target):
    """Find bounded, owner-scoped candidates for an import."""
    from aegis.storage import discovery
    from aegis.services.job_adapters import safe_link

    amazon_id = amazon_posting_id(target.original_url)

    import json

    def encoded_identity(url):
        identity = recognized_identity(url)

        return (
            json.dumps(identity, separators=(",", ":"))
            if identity is not None
            else None
        )

    connection.create_function(
        "aegis_import_identity",
        1,
        encoded_identity,
        deterministic=True,
    )

    rows = connection.execute("""
        SELECT
            j.id, j.external_id, j.posting_url,
            j.last_seen_at,
            s.provider, s.board,
            a.application_id,
            EXISTS (
                SELECT 1 FROM job_import_references r
                WHERE r.user_id = j.user_id AND r.provider = s.provider
                    AND r.board = s.board AND r.external_id = j.external_id
                    AND r.original_url = ?
            ) AS submitted_alias,
            length(trim(j.description)) AS description_length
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
                j.posting_url = ?
                OR (s.provider = 'manual' AND s.board = 'web-imports' AND EXISTS (
                    SELECT 1 FROM job_import_references r
                    WHERE r.user_id = j.user_id AND r.provider = s.provider
                        AND r.board = s.board AND r.external_id = j.external_id
                        AND r.original_url = ?
                ))
                OR (
                    s.provider = 'manual' AND ? IS NOT NULL
                    AND (j.posting_url LIKE 'https://www.amazon.jobs/%'
                        OR j.posting_url LIKE 'https://amazon.jobs/%')
                    AND (j.posting_url LIKE '%/jobs/' || ? || '/%'
                        OR j.posting_url LIKE '%/jobs/' || ? || '?%'
                        OR j.posting_url LIKE '%/jobs/' || ?)
                )
                OR (
                    s.provider = 'manual'
                    AND ? IS NOT NULL
                    AND aegis_import_identity(j.posting_url) = ?
                )
                OR (
                    s.provider = ?
                    AND (CASE WHEN s.provider = 'ashby'
                        THEN lower(s.board) ELSE s.board END) = ?
                    AND j.external_id = ?
                )
            )
        ORDER BY
            CASE WHEN a.application_id IS NOT NULL
                THEN 0 ELSE 1 END,
            CASE WHEN s.provider = 'manual'
                THEN 0 ELSE 1 END,
            description_length DESC,
            j.last_seen_at DESC,
            j.id DESC
        LIMIT 301
    """, (
        target.original_url,
        user_id,
        target.original_url,
        target.original_url,
        amazon_id,
        amazon_id,
        amazon_id,
        amazon_id,
        target.provider,
        encoded_identity(target.original_url),
        target.provider,
        target.board,
        target.external_id,
    )).fetchall()

    if len(rows) > 300:
        raise discovery.SourceConflict(
            "Ambiguous import matches"
        )

    identity = recognized_identity(target.original_url)
    candidates = []

    for row in rows:
        if row["provider"] == "manual":
            validate_manual_reference(row["posting_url"])

            matches = (
                row["posting_url"] == target.original_url
                or (row["board"] == "web-imports" and row["submitted_alias"])
                or (amazon_id is not None and amazon_posting_id(row["posting_url"]) == amazon_id)
                or (
                    identity is not None
                    and recognized_identity(
                        row["posting_url"]
                    ) == identity
                )
            )

            if matches:
                candidates.append(row)

            continue

        if safe_link(
            row["posting_url"],
            row["provider"],
            row["board"],
            row["external_id"],
        ):
            candidates.append(row)

    application_ids = {
        row["application_id"]
        for row in candidates
        if row["application_id"] is not None
    }

    if len(application_ids) > 1:
        raise discovery.SourceConflict(
            "Conflicting existing applications"
        )

    urls = {
        row["posting_url"] for row in candidates
    }

    if len(urls) > 1:
        for row in candidates:
            if row["provider"] == "manual" and row["board"] == "web-imports" and row["submitted_alias"]:
                continue
            if amazon_id is not None and row["provider"] == "manual" and amazon_posting_id(row["posting_url"]) == amazon_id:
                continue
            if row["provider"] == "manual":
                matches = (
                    recognized_identity(
                        row["posting_url"]
                    ) == identity
                )
            else:
                matches = (
                    row["provider"],
                    row["board"].lower() if row["provider"] == "ashby" else row["board"],
                    row["external_id"],
                ) == identity

            if identity is None or not matches:
                raise discovery.SourceConflict(
                    "Conflicting import matches"
                )

    return candidates


def resolve_cached_job(user_id, value, path):
    """Resolve an imported URL against owner-scoped cached jobs.

    This operation is read-only and performs no network requests.
    Ambiguous matches are not silently consolidated.
    """
    from aegis.storage.database import connect
    from aegis.storage import discovery

    target = recognize_job_url(value)

    with connect(path) as connection:
        connection.execute("BEGIN")

        candidates = matching_import_rows(
            connection, user_id, target,
        )

    if candidates:
        job = discovery.get_job(
            user_id, candidates[0]["id"], path,
        )

        return {
            "result": "existing",
            "original_url": target.original_url,
            "job": job,
        }

    return {
        "result": "retrieval_required",
        "original_url": target.original_url,
        "provider": target.provider,
        "board": target.board,
        "external_id": target.external_id,
        "job": None,
    }


def retrieve_limited_posting(
    user_id,
    target,
    path,
    cached,
    check_permission,
    previous,
    *,
    capture_public=None,
):
    """Try one exact public posting when board size prevents retrieval.

    Do not bypass cooldowns, disabled sources, permission failures,
    authentication requirements or provider access restrictions.
    """
    if (
        not target.supported
        or previous.get("result") != "manual_required"
        or previous.get("reason") != "retrieval_limited"
    ):
        return previous

    from aegis.services.web_job_import import retrieve_web_job

    check_permission()

    return retrieve_web_job(
        user_id,
        target,
        path,
        cached,
        check_permission,
        capture_public=capture_public,
        expected_identity=(
            target.provider,
            target.board,
            target.external_id,
        ),
    )


def retrieve_import_job(
    user_id,
    value,
    path,
    *,
    check_session,
    capture_public=None,
):
    """Resolve a job through the existing trusted refresh service.

    Use trusted provider retrieval first. For oversized boards,
    allow one security-reviewed exact public posting retrieval.
    Never silently create or enable a recurring source.
    """
    import os

    from aegis.security.request_storage import public_runtime
    from aegis.services.job_provider_registry import resolve_provider
    from aegis.services.job_refresh import (
        refresh_source,
        require_discovery_enabled,
    )
    from aegis.storage import discovery

    def check_permission():
        check_session()
        require_discovery_enabled(path)

    check_session()

    cached = resolve_cached_job(user_id, value, path)

    if cached["result"] != "retrieval_required":
        return cached

    target = recognize_job_url(value)

    def fallback(reason, refresh_result=None):
        return {
            **cached,
            "result": "manual_required",
            "reason": reason,
            "refresh_result": refresh_result,
        }

    if (
        public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO") == "1"
    ):
        return fallback("owner_retrieval_required")

    check_permission()

    if not target.supported:
        from aegis.services.web_job_import import (
            retrieve_web_job,
        )

        return retrieve_web_job(
            user_id, target, path,
            cached, check_permission,
            capture_public=capture_public,
        )

    try:
        resolve_provider(target.provider)
    except ValueError:
        return fallback("provider_unavailable")

    source = next(
        (
            row
            for row in discovery.list_sources(user_id, path)
            if row["provider"] == target.provider
            and (row["board"].lower() if target.provider == "ashby" else row["board"]) == target.board
        ),
        None,
    )

    if source is None:
        previous = retrieve_single_posting(
            user_id, target, path, cached, check_permission,
        )

        return retrieve_limited_posting(
            user_id, target, path, cached,
            check_permission, previous,
            capture_public=capture_public,
        )

    if not source["enabled"]:
        return fallback("source_disabled")

    check_permission()

    outcome = refresh_source(
        user_id,
        source["id"],
        path,
        force=True,
        expected_revision=source["revision"],
        before_write=check_permission,
        owner_authorized=True,
        requested_posting=target.external_id,
    )

    check_permission()

    resolved = resolve_cached_job(
        user_id, value, path,
    )

    if resolved["result"] == "existing":
        return {
            **resolved,
            "refresh_result": outcome["result"],
        }

    if outcome["result"] == "limited":
        return retrieve_limited_posting(
            user_id, target, path, cached,
            check_permission,
            fallback("retrieval_limited", outcome["result"]),
            capture_public=capture_public,
        )

    if outcome["result"] == "failed":
        return fallback(
            "retrieval_failed", outcome["result"],
        )

    if outcome["result"] == "cooldown":
        # The refresh cooldown governs recurring snapshots. Exact imports
        # still have their own bounded transport and import concurrency limit.
        single = retrieve_single_posting(
            user_id, target, path, cached, check_permission, source=source,
        )
        if single["job"] is not None:
            return single
        return fallback(
            "provider_cooldown", outcome["result"],
        )

    return fallback(
        "posting_not_found", outcome["result"],
    )


def retrieve_single_posting(user_id, target, path, cached, check_permission, *, source=None):
    """Read a trusted provider board, persist only the requested posting."""
    import time
    from uuid import uuid4
    from aegis.schemas.discovery import (
        JobSourceInput, JobListing, MAX_SOURCES, MAX_CACHE_BYTES,
        MAX_LISTINGS_PER_SOURCE,
    )
    from aegis.services.job_fetcher import (
        fetch_jobs, SourceFetchFailed, SourceBoardLimited,
    )
    from aegis.services.job_adapters import safe_link
    from aegis.services.job_source_catalog import CATALOG
    from aegis.storage.database import connect
    from aegis.storage import discovery

    def fallback(reason):
        return {**cached, "result": "manual_required", "reason": reason}

    board = source["board"] if source else target.board
    label = source["company"] if source else next((
        entry.name for entry in CATALOG.values()
        if entry.provider == target.provider and entry.board == target.board
    ), f"Unverified employer (board: {target.board})")
    fetch_source = JobSourceInput(provider=target.provider, board=board,
                                  company=label, enabled=True)
    check_permission()
    try:
        listings = fetch_jobs(fetch_source)
    except SourceBoardLimited:
        return fallback("retrieval_limited")
    except SourceFetchFailed:
        return fallback("retrieval_failed")

    check_permission()
    matches = [item for item in listings if item.external_id == target.external_id]
    if len(matches) != 1:
        return fallback("posting_not_found" if not matches else "retrieval_failed")
    item = JobListing.model_validate(matches[0].model_dump())
    if not safe_link(item.posting_url, target.provider, board, target.external_id):
        return fallback("retrieval_failed")
    if item.apply_url and not safe_link(item.apply_url, target.provider, board, target.external_id):
        return fallback("retrieval_failed")
    # Match recognized provider URLs to the exact requested board and posting.
    identity = recognized_identity(item.posting_url)
    if identity is not None and identity != (target.provider, target.board, target.external_id):
        return fallback("retrieval_failed")

    check_permission()
    now = int(time.time())
    created = False
    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")
        existing = matching_import_rows(c, user_id, target)
        if existing:
            identifier = existing[0]["id"]
        else:
            row = c.execute("""
                SELECT id, enabled, import_only, revision FROM job_sources
                WHERE user_id = ? AND provider = ? AND board = ?
            """, (user_id, target.provider, board)).fetchone()
            if source and (row is None or row["id"] != source["id"]
                           or row["revision"] != source["revision"] or not row["enabled"]):
                raise discovery.SourceConflict("Source changed; retry import")
            if not source and row is not None and (not row["enabled"] or not row["import_only"]):
                raise discovery.SourceConflict("Source changed; retry import")
            if row is None:
                count = c.execute("""
                    SELECT COUNT(*) FROM job_sources
                    WHERE user_id = ? AND provider != 'manual'
                """, (user_id,)).fetchone()[0]
                if count >= MAX_SOURCES:
                    return fallback("retrieval_limited")
                source_id = str(uuid4())
                c.execute("""
                    INSERT INTO job_sources (id, user_id, provider, board,
                        company, enabled, import_only, created_at, updated_at,
                        last_attempt_at, last_success_at, last_result)
                    VALUES (?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, 'success')
                """, (source_id, user_id, target.provider, target.board, label,
                      now, now, now, now))
            else:
                source_id = row["id"]
            previous = c.execute("""
                SELECT id FROM job_listings
                WHERE user_id = ? AND source_id = ? AND external_id = ?
            """, (user_id, source_id, item.external_id)).fetchone()
            count = c.execute("""
                SELECT COUNT(*) FROM job_listings WHERE user_id = ? AND source_id = ?
            """, (user_id, source_id)).fetchone()[0]
            if previous is None and count >= MAX_LISTINGS_PER_SOURCE:
                raise discovery.SourceConflict("Import storage limit reached")
            identifier = previous["id"] if previous else str(uuid4())
            c.execute("""
                INSERT INTO job_listings (id, user_id, source_id, external_id,
                    title, location, department, description, employment_type,
                    work_mode, posting_url, apply_url, published_at,
                    first_seen_at, last_seen_at, is_open, employer_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(user_id, source_id, external_id) DO UPDATE SET
                    title=excluded.title, location=excluded.location,
                    department=excluded.department, description=excluded.description,
                    employment_type=excluded.employment_type, work_mode=excluded.work_mode,
                    posting_url=excluded.posting_url, apply_url=excluded.apply_url,
                    published_at=excluded.published_at, last_seen_at=excluded.last_seen_at,
                    is_open=1, employer_name=excluded.employer_name
            """, (identifier, user_id, source_id, item.external_id, item.title,
                  item.location, item.department, item.description,
                  item.employment_type, item.work_mode, item.posting_url,
                  item.apply_url, item.published_at, now, now, item.employer_name))
            if discovery.listing_storage_bytes(c, user_id) > MAX_CACHE_BYTES:
                raise discovery.SourceConflict("Combined listing storage limit reached")
            created = True
        store_import_reference(c, user_id, identifier, target.original_url)
    return {"result": "imported" if created else "existing", "created": created,
            "original_url": target.original_url,
            "job": discovery.get_job(user_id, identifier, path)}


def validate_manual_reference(value):
    """Validate a stored reference without trusting or fetching it."""
    import ipaddress

    target = recognize_job_url(value)
    parsed = urlsplit(target.original_url)
    host = parsed.hostname

    if (
        "." not in host
        or host.endswith(".")
        or host.endswith((
            ".local", ".localhost", ".internal",
            ".home", ".lan", ".onion",
        ))
        or parsed.path.startswith("//")
        or not all(
            re.fullmatch(
                r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
                label,
            )
            for label in host.split(".")
        )
        or not re.fullmatch(
            r"[a-z][a-z0-9-]{1,62}",
            host.rsplit(".", 1)[-1],
        )
    ):
        raise ValueError("Invalid manual job reference")

    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("IP address references unavailable")

    return target.original_url


MAX_MANUAL_IMPORTS = 200
MAX_MANUAL_IMPORT_BYTES = 16 * 1024 * 1024


def create_manual_job(user_id, request, path):
    """Persist user-provided text without network or AI execution."""
    import hashlib
    import time

    from uuid import uuid4

    from aegis.schemas.discovery import ManualJobInput
    from aegis.storage.database import connect
    from aegis.storage import discovery

    request = ManualJobInput.model_validate(
        request.model_dump()
    )

    url = validate_manual_reference(
        request.original_url
    )

    target = recognize_job_url(url)

    external_id = hashlib.sha256(
        url.encode("utf-8")
    ).hexdigest()

    now = int(time.time())

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        existing = matching_import_rows(
            connection, user_id, target,
        )

        if existing:
            identifier = existing[0]["id"]
            created = False

        else:
            source = connection.execute("""
                SELECT id FROM job_sources
                WHERE user_id = ?
                    AND provider = 'manual'
                    AND board = 'imports'
            """, (user_id,)).fetchone()

            source_id = (
                source["id"] if source else str(uuid4())
            )

            count, size = connection.execute("""
                SELECT COUNT(*), COALESCE(SUM(
                    length(CAST(description AS BLOB)) +
                    length(CAST(title AS BLOB)) +
                    length(CAST(employer_name AS BLOB)) +
                    length(CAST(posting_url AS BLOB)) +
                    length(CAST(location AS BLOB)) +
                    length(CAST(employment_type AS BLOB))
                    + 512
                ), 0)
                FROM job_listings
                WHERE user_id = ? AND source_id = ?
            """, (user_id, source_id)).fetchone()

            incoming = (
                len(request.model_dump_json().encode("utf-8"))
                + 512
            )

            if (
                count >= MAX_MANUAL_IMPORTS
                or size + incoming > MAX_MANUAL_IMPORT_BYTES
            ):
                raise discovery.SourceConflict(
                    "Manual import storage limit reached"
                )

            if source is None:
                connection.execute("""
                    INSERT INTO job_sources (
                        id, user_id, provider, board,
                        company, enabled,
                        created_at, updated_at
                    )
                    VALUES (
                        ?, ?, 'manual', 'imports',
                        'Manual imports', 1, ?, ?
                    )
                """, (source_id, user_id, now, now))

            identifier = str(uuid4())

            connection.execute("""
                INSERT INTO job_listings (
                    id, user_id, source_id, external_id,
                    title, employer_name, location,
                    description, employment_type,
                    work_mode, posting_url,
                    first_seen_at, last_seen_at, is_open
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, 1
                )
            """, (
                identifier, user_id, source_id,
                external_id,
                request.title,
                request.company,
                request.location,
                request.description,
                request.employment_type,
                request.work_mode,
                url,
                now, now,
            ))

            from aegis.schemas.discovery import MAX_CACHE_BYTES

            if (
                discovery.listing_storage_bytes(
                    connection, user_id,
                ) > MAX_CACHE_BYTES
            ):
                raise discovery.SourceConflict(
                    "Combined listing storage limit reached"
                )

            created = True

        store_import_reference(
            connection, user_id, identifier, url,
        )

    return {
        "result": "imported" if created else "existing",
        "created": created,
        "original_url": url,
        "job": discovery.get_job(
            user_id, identifier, path,
        ),
    }


def manual_edit_token(job):
    import hashlib
    import json

    fields = (
        "id", "external_id", "title", "employer_name",
        "description", "location", "employment_type",
        "work_mode", "posting_url", "last_seen_at",
    )

    payload = json.dumps(
        [job[field] for field in fields],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(payload).hexdigest()


def manage_manual_job(
    user_id, request, path,
):
    import hmac
    import time

    from aegis.schemas.discovery import (
        ManualJobAction,
        MAX_CACHE_BYTES,
    )
    from aegis.storage.database import connect
    from aegis.storage import discovery

    request = ManualJobAction.model_validate(
        request.model_dump()
    )

    if request.action == "update":
        if request.manual is None:
            raise ValueError("Manual details required")
    elif request.manual is not None:
        raise ValueError("Unexpected manual details")

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT j.*
            FROM job_listings j
            JOIN job_sources s
                ON s.id = j.source_id
                AND s.user_id = j.user_id
            WHERE j.user_id = ?
                AND j.id = ?
                AND s.provider = 'manual'
                AND s.board = 'imports'
                AND s.enabled = 1
                AND j.is_open = 1
        """, (user_id, request.id)).fetchone()

        if row is None:
            raise discovery.SourceNotFound()

        if not hmac.compare_digest(
            manual_edit_token(row),
            request.expected_token,
        ):
            raise discovery.SourceConflict(
                "Manual import changed"
            )

        if request.action == "delete":
            # Applications and durable application links
            # remain independent of the listing cache.
            saved = connection.execute("""
                SELECT 1 FROM job_application_links
                WHERE user_id = ?
                    AND provider = 'manual'
                    AND board = 'imports'
                    AND external_id = ?
            """, (
                user_id, row["external_id"],
            )).fetchone()

            if saved is None:
                connection.execute("""
                    DELETE FROM job_import_references
                    WHERE user_id = ?
                        AND provider = 'manual'
                        AND board = 'imports'
                        AND external_id = ?
                """, (
                    user_id, row["external_id"],
                ))

            connection.execute("""
                DELETE FROM job_listings
                WHERE user_id = ? AND id = ?
            """, (user_id, request.id))

            return {
                "deleted": True,
                "id": request.id,
            }

        manual = request.manual

        url = validate_manual_reference(
            manual.original_url
        )

        if url != row["posting_url"]:
            raise ValueError(
                "Original posting reference is immutable"
            )

        connection.execute("""
            UPDATE job_listings
            SET title = ?,
                employer_name = ?,
                description = ?,
                location = ?,
                employment_type = ?,
                work_mode = ?,
                last_seen_at = ?
            WHERE user_id = ? AND id = ?
        """, (
            manual.title,
            manual.company,
            manual.description,
            manual.location,
            manual.employment_type,
            manual.work_mode,
            max(
                int(time.time()),
                row["last_seen_at"] + 1,
            ),
            user_id,
            request.id,
        ))

        size = connection.execute("""
            SELECT COALESCE(SUM(
                length(CAST(description AS BLOB)) +
                length(CAST(title AS BLOB)) +
                length(CAST(employer_name AS BLOB)) +
                length(CAST(posting_url AS BLOB)) +
                length(CAST(location AS BLOB)) +
                length(CAST(employment_type AS BLOB))
                + 512
            ), 0)
            FROM job_listings
            WHERE user_id = ? AND source_id = ?
        """, (
            user_id, row["source_id"],
        )).fetchone()[0]

        if (
            size > MAX_MANUAL_IMPORT_BYTES
            or discovery.listing_storage_bytes(
                connection, user_id,
            ) > MAX_CACHE_BYTES
        ):
            raise discovery.SourceConflict(
                "Listing storage limit reached"
            )

    return {
        "updated": True,
        "job": discovery.get_job(
            user_id, request.id, path,
        ),
    }

MAX_IMPORT_REFERENCES = 1000
MAX_REFERENCES_PER_IDENTITY = 25


def remember_import_reference(
    user_id, identifier, value, path,
):
    """Store an explicitly submitted URL as untrusted provenance."""
    from aegis.storage.database import connect
    from aegis.storage import discovery

    url = validate_manual_reference(value)

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        store_import_reference(
            connection, user_id, identifier, url,
        )

    return discovery.get_job(
        user_id, identifier, path,
    )


def store_import_reference(connection, user_id, identifier, value, *, verified_redirect=False):
    import time
    from aegis.storage import discovery

    url = validate_manual_reference(value)
    target = recognize_job_url(url)

    job = connection.execute("""
        SELECT
            s.provider, s.board,
            j.external_id, j.posting_url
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
        raise discovery.SourceNotFound()

    identity = (
        job["provider"],
        job["board"],
        job["external_id"],
    )

    recognized = (
        target.provider,
        target.board,
        target.external_id,
    )

    same_identity = (
        target.supported
        and recognized == identity
    )

    if job["provider"] == "manual":
        original = recognize_job_url(
            job["posting_url"]
        )

        same_identity = (
            target.supported
            and original.supported
            and recognized == (
                original.provider,
                original.board,
                original.external_id,
            )
        )
        amazon_id = amazon_posting_id(url)
        same_identity = same_identity or (
            amazon_id is not None
            and amazon_id == amazon_posting_id(job["posting_url"])
        )

    key = (user_id, *identity, url)

    exists = connection.execute("""
        SELECT 1 FROM job_import_references
        WHERE user_id = ?
            AND provider = ?
            AND board = ?
            AND external_id = ?
            AND original_url = ?
    """, key).fetchone()

    if (exists is None and url != job["posting_url"] and not same_identity
            and not (verified_redirect and identity[:2] == ("manual", "web-imports"))):
        raise discovery.SourceConflict("Unrelated import reference")

    if exists is None:
        count = connection.execute("""
            SELECT COUNT(*)
            FROM job_import_references
            WHERE user_id = ?
        """, (user_id,)).fetchone()[0]

        identity_count = connection.execute("""
            SELECT COUNT(*)
            FROM job_import_references
            WHERE user_id = ?
                AND provider = ?
                AND board = ?
                AND external_id = ?
        """, (user_id, *identity)).fetchone()[0]

        if (
            count >= MAX_IMPORT_REFERENCES
            or identity_count >= MAX_REFERENCES_PER_IDENTITY
        ):
            raise discovery.SourceConflict(
                "Import reference limit reached"
            )

        connection.execute("""
            INSERT INTO job_import_references (
                user_id, provider, board,
                external_id, original_url, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (*key, int(time.time())))
