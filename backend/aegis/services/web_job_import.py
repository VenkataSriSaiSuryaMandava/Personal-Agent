"""Owner-scoped public webpage job imports."""

import hashlib
import os
import re
import time

from urllib.parse import urlsplit
from uuid import uuid4

from aegis.schemas.discovery import MAX_CACHE_BYTES
from aegis.security.request_storage import public_runtime
from aegis.storage.database import connect
from aegis.storage import discovery

WEB_BOARD = "web-imports"
MAX_WEB_IMPORTS = 200


def google_public_posting(value):
    """Map a recognized Google job locator to its anonymous public page."""
    url = urlsplit(value)
    if url.hostname == "www.google.com":
        prefix = "/about/careers/applications"
    elif url.hostname == "careers.google.com":
        prefix = ""
    else:
        return None
    route = re.fullmatch(
        re.escape(prefix) + r"(?:/u/[0-9]{1,3})?/jobs/results/([0-9]{10,24})(-[a-zA-Z0-9-]+)?/?",
        url.path,
    )
    if not route:
        return None
    identifier, slug = route.groups()
    return identifier, f"https://www.google.com/about/careers/applications/jobs/results/{identifier}{slug or ''}"


def retrieve_web_job(
    user_id, target, path, cached, check_permission,
    *, capture_public=None, expected_identity=None,
):
    from aegis.services.public_job_page import (
        PageRejected,
        PageUnavailable,
        retrieve_bounded,
    )
    from aegis.services.job_import import (
        matching_import_rows,
        recognize_job_url,
        recognized_identity,
        store_import_reference,
        validate_manual_reference,
    )

    def fallback(reason):
        return {
            **cached,
            "result": "manual_required",
            "reason": reason,
        }

    if (
        user_id != 1
        or public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
    ):
        return fallback("owner_retrieval_required")

    check_permission()

    google = google_public_posting(target.original_url)
    try:
        item = retrieve_bounded(
            google[1] if google else target.original_url,
            check_permission=check_permission,
            **({"allow_evidence": True}
               if capture_public is not None else {}),
        )
    except PageRejected:
        return fallback("security_rejected")
    except PageUnavailable as exc:
        return fallback(exc.reason)

    check_permission()

    if "public_evidence" in item:
        if capture_public is None:
            return fallback("extraction_incomplete")

        evidence = item["public_evidence"]
        final = evidence["final_url"]

        if google:
            resolved = google_public_posting(final)

            if (
                not resolved
                or resolved[0] != google[0]
                or "/u/" in urlsplit(final).path
            ):
                return fallback("extraction_incomplete")

        if expected_identity is not None and (
            recognized_identity(target.original_url)
                != expected_identity
            or recognized_identity(final)
                != expected_identity
        ):
            return fallback("extraction_incomplete")

        capture_public(item)

        return fallback("ai_extraction_required")

    if google:
        final = item.get("final_url", "")
        resolved = google_public_posting(final)
        if not resolved or resolved[0] != google[0] or "/u/" in urlsplit(final).path:
            return fallback("extraction_incomplete")

    if expected_identity is not None:
        # A redirect must not turn the requested job into
        # an unrelated listing or a different employer.
        if (
            not target.supported
            or recognized_identity(target.original_url)
                != expected_identity
            or recognized_identity(item.get("final_url"))
                != expected_identity
        ):
            return fallback("extraction_incomplete")

    if capture_public is not None:
        capture_public(item)

    requested_url = target.original_url
    url = validate_manual_reference(item.get("final_url", requested_url))
    resolved_target = recognize_job_url(url)
    now = int(time.time())
    external_id = hashlib.sha256(
        url.encode("utf-8")
    ).hexdigest()

    created = False

    with connect(path) as c:
        c.execute("BEGIN IMMEDIATE")

        existing = matching_import_rows(
            c, user_id, target,
        )
        if not existing and url != requested_url:
            existing = [
                row for row in matching_import_rows(c, user_id, resolved_target)
                if row["provider"] == "manual" and row["board"] == WEB_BOARD
            ]

        if existing:
            identifier = existing[0]["id"]

        else:
            source = c.execute("""
                SELECT id FROM job_sources
                WHERE user_id = ?
                  AND provider = 'manual'
                  AND board = ?
                  AND import_only = 1
                  AND enabled = 1
            """, (user_id, WEB_BOARD)).fetchone()

            if source:
                source_id = source["id"]
            else:
                source_id = str(uuid4())

                c.execute("""
                    INSERT INTO job_sources (
                        id, user_id, provider, board,
                        company, enabled, import_only,
                        created_at, updated_at,
                        last_success_at, last_result
                    )
                    VALUES (
                        ?, ?, 'manual', ?,
                        'Employer unavailable', 1, 1,
                        ?, ?, ?, 'success'
                    )
                """, (
                    source_id, user_id, WEB_BOARD,
                    now, now, now,
                ))

            count = c.execute("""
                SELECT COUNT(*) FROM job_listings
                WHERE user_id = ? AND source_id = ?
            """, (user_id, source_id)).fetchone()[0]

            if count >= MAX_WEB_IMPORTS:
                raise discovery.SourceConflict(
                    "Web import storage limit reached"
                )

            identifier = str(uuid4())

            c.execute("""
                INSERT INTO job_listings (
                    id, user_id, source_id, external_id,
                    title, employer_name, description,
                    location, employment_type, work_mode,
                    posting_url, published_at, department, first_seen_at,
                    last_seen_at, is_open
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, 1
                )
            """, (
                identifier, user_id, source_id,
                external_id,
                item["title"],
                item["company"],
                item["description"],
                item["location"],
                item["employment_type"],
                item["work_mode"],
                url, item.get("published_at"), item.get("department", ""), now, now,
            ))

            if discovery.listing_storage_bytes(
                c, user_id
            ) > MAX_CACHE_BYTES:
                raise discovery.SourceConflict(
                    "Combined storage limit reached"
                )

            created = True

        store_import_reference(
            c, user_id, identifier, requested_url, verified_redirect=url != requested_url,
        )

    return {
        "result": "imported" if created else "existing",
        "created": created,
        "original_url": requested_url,
        "job": discovery.get_job(
            user_id, identifier, path,
        ),
    }
