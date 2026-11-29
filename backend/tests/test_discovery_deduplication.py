"""Non-destructive exact-URL discovery deduplication."""

from aegis.schemas.discovery import JobSourceInput, JobListing
from aegis.storage import discovery
from aegis.storage.database import connect


URL = "https://boards.greenhouse.io/synthetic/jobs/123"


def populate(path):
    ids = []

    for index in range(2):
        source = discovery.create_source(
            1,
            JobSourceInput(
                provider="greenhouse",
                board=f"synthetic-{index}",
                company="Synthetic Company",
            ),
            path,
        )

        discovery.cache_snapshot(
            1,
            source["id"],
            source["revision"],
            [
                JobListing(
                    external_id="123",
                    title="Software Engineer",
                    posting_url=URL,
                    description=(
                        "Python engineering requirements"
                        if index else ""
                    ),
                    location="California",
                ),
                JobListing(
                    external_id=str(200 + index),
                    title="Software Engineer",
                    posting_url=(
                        "https://boards.greenhouse.io/"
                        f"synthetic/jobs/{200 + index}"
                    ),
                    location="California",
                ),
            ],
            path,
        )

        with connect(path) as c:
            identifier = c.execute("""
                SELECT id FROM job_listings
                WHERE user_id = 1 AND source_id = ?
                    AND external_id = '123'
            """, (source["id"],)).fetchone()[0]

        ids.append(identifier)

    return ids


def test_exact_url_grouping(authenticated_environment):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    jobs = discovery.list_jobs(1, path)["jobs"]

    assert len(jobs) == 3

    duplicates = [
        job for job in jobs
        if job["posting_url"] == URL
    ]

    assert len(duplicates) == 1
    assert duplicates[0]["id"] == ids[1]
    assert duplicates[0]["matching_source_count"] == 2

    # Both original records remain independently readable.
    for identifier in ids:
        assert discovery.get_job(
            1, identifier, path,
        )["posting_url"] == URL

    with connect(path) as c:
        assert c.execute("""
            SELECT COUNT(*) FROM job_listings
        """).fetchone()[0] == 4


def test_pagination_after_grouping(authenticated_environment):
    _, _, _, path, _ = authenticated_environment

    populate(path)

    offset = 0
    urls = []

    for _ in range(4):
        page = discovery.list_jobs(
            1, path, limit=1, offset=offset,
        )

        urls.extend(
            job["posting_url"] for job in page["jobs"]
        )

        if page["next_offset"] is None:
            break

        offset = page["next_offset"]

    assert len(urls) == 3
    assert len(set(urls)) == 3
    assert page["next_offset"] is None


def test_saved_record_prioritized(authenticated_environment):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    saved = discovery.save_job(1, ids[0], path)

    jobs = discovery.list_jobs(1, path)["jobs"]

    job = next(
        job for job in jobs
        if job["posting_url"] == URL
    )

    assert job["id"] in ids
    assert job["application_id"] == saved["application_id"]

    repeated = discovery.save_job(1, ids[1], path)

    assert repeated["created"] is False
    assert repeated["application_id"] == saved["application_id"]


def test_filtered_results_preserved(authenticated_environment):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    jobs = discovery.list_jobs(
        1, path, query="Python",
    )["jobs"]

    assert len(jobs) == 1
    assert jobs[0]["id"] == ids[1]


def test_owner_isolation(authenticated_environment):
    _, _, _, path, _ = authenticated_environment

    populate(path)

    assert discovery.list_jobs(
        2, path,
    )["jobs"] == []


def test_persistent_application_provenance(
    authenticated_environment,
):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    first = discovery.save_job(1, ids[0], path)

    application_id = first["application_id"]

    with connect(path) as c:
        before = tuple(c.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (application_id,)).fetchone())

    second = discovery.save_job(1, ids[1], path)

    assert second["created"] is False
    assert second["application_id"] == application_id

    # Repeated saves remain idempotent.
    assert discovery.save_job(
        1, ids[1], path,
    ) == second

    for identifier in ids:
        assert discovery.get_job(
            1, identifier, path,
        )["application_id"] == application_id

    with connect(path) as c:
        links = c.execute("""
            SELECT provider, board, external_id
            FROM job_application_links
            WHERE user_id = 1
                AND application_id = ?
            ORDER BY board
        """, (application_id,)).fetchall()

        assert len(links) == 2

        assert {
            row["board"] for row in links
        } == {"synthetic-0", "synthetic-1"}

        after = tuple(c.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (application_id,)).fetchone())

        assert before == after

        assert c.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 1

        assert not c.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    # Removing a configured source must not erase
    # saved application provenance.
    sources = discovery.list_sources(1, path)

    for source in sources:
        discovery.delete_source(
            1,
            source["id"],
            source["revision"],
            path,
        )

    with connect(path) as c:
        assert c.execute("""
            SELECT COUNT(*) FROM job_application_links
            WHERE user_id = 1
                AND application_id = ?
        """, (application_id,)).fetchone()[0] == 2

        assert tuple(c.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (application_id,)).fetchone()) == before


def test_original_urls_survive_cache_deletion(
    authenticated_environment,
):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    saved = discovery.save_job(1, ids[0], path)

    for identifier in ids:
        job = discovery.get_job(1, identifier, path)
        assert job["application_id"] == saved["application_id"]

    for source in discovery.list_sources(1, path):
        discovery.delete_source(
            1, source["id"], source["revision"], path,
        )

    with connect(path) as c:
        links = c.execute("""
            SELECT posting_url, board
            FROM job_application_links
            WHERE user_id = 1 AND application_id = ?
        """, (saved["application_id"],)).fetchall()

        assert len(links) == 2
        assert all(row["posting_url"] == URL for row in links)

        assert c.execute("""
            SELECT COUNT(*) FROM job_listings
        """).fetchone()[0] == 0

        assert c.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 1


def test_conflicting_applications_are_not_merged(
    authenticated_environment,
):
    import pytest

    from aegis.schemas.workspaces import WorkspaceRecord
    from aegis.storage.workspaces import create_record

    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    for title in ("Application A", "Application B"):
        create_record(
            1,
            "jobs",
            WorkspaceRecord(
                title=title,
                detail="Synthetic Company",
                status="saved",
                reference=URL,
            ),
            path,
        )

    with pytest.raises(discovery.SourceConflict):
        discovery.save_job(1, ids[0], path)

    with connect(path) as c:
        assert c.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 2

        assert c.execute("""
            SELECT COUNT(*) FROM job_application_links
        """).fetchone()[0] == 0


def test_late_source_reconciliation(
    authenticated_environment,
):
    from aegis.schemas.discovery import JobListing

    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    saved = discovery.save_job(1, ids[0], path)

    source = discovery.create_source(
        1,
        JobSourceInput(
            provider="greenhouse",
            board="synthetic-late",
            company="Synthetic Company",
        ),
        path,
    )

    discovery.cache_snapshot(
        1,
        source["id"],
        source["revision"],
        [
            JobListing(
                external_id="123",
                title="Software Engineer",
                posting_url=URL,
            ),
        ],
        path,
    )

    repeated = discovery.save_job(1, ids[0], path)

    assert repeated["created"] is False
    assert repeated["application_id"] == saved["application_id"]

    with connect(path) as c:
        rows = c.execute("""
            SELECT board, posting_url
            FROM job_application_links
            WHERE user_id = 1 AND application_id = ?
        """, (saved["application_id"],)).fetchall()

        assert len(rows) == 3
        assert all(row["posting_url"] == URL for row in rows)


def test_legacy_link_url_backfill(
    authenticated_environment,
):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    saved = discovery.save_job(1, ids[0], path)

    with connect(path) as c:
        c.execute("""
            UPDATE job_application_links
            SET posting_url = ''
            WHERE user_id = 1 AND application_id = ?
        """, (saved["application_id"],))

    repeated = discovery.save_job(1, ids[0], path)

    assert repeated["created"] is False
    assert repeated["application_id"] == saved["application_id"]

    with connect(path) as c:
        rows = c.execute("""
            SELECT posting_url
            FROM job_application_links
            WHERE user_id = 1 AND application_id = ?
        """, (saved["application_id"],)).fetchall()

        assert len(rows) == 2
        assert all(row["posting_url"] == URL for row in rows)


def test_edited_reference_preserves_identity(
    authenticated_environment,
):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    saved = discovery.save_job(1, ids[0], path)

    with connect(path) as c:
        c.execute("""
            UPDATE workspace_records
            SET payload = json_set(
                payload, '$.reference',
                'https://example.invalid/updated-reference'
            ),
            revision = revision + 1
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],))

        before = tuple(c.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],)).fetchone())

    repeated = discovery.save_job(1, ids[0], path)

    assert repeated["created"] is False
    assert repeated["application_id"] == saved["application_id"]

    with connect(path) as c:
        after = tuple(c.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],)).fetchone())

        assert before == after

        assert c.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 1


def test_related_source_details(
    authenticated_environment,
):
    client, _, _, path, _ = authenticated_environment

    ids = populate(path)

    job = discovery.get_job(1, ids[0], path)

    assert len(job["related_sources"]) == 2

    assert all(
        item["posting_url"] == URL
        and not item["saved"]
        for item in job["related_sources"]
    )

    assert not job["related_sources_truncated"]

    saved = discovery.save_job(1, ids[0], path)

    response = client.get(
        "/api/v1/career/job",
        params={"id": ids[0]},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["application_id"] == saved["application_id"]
    assert len(result["related_sources"]) == 2

    assert all(
        item["saved"]
        and item["saved_posting_url"] == URL
        for item in result["related_sources"]
    )


def test_historical_source_details(
    authenticated_environment,
):
    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    discovery.save_job(1, ids[0], path)

    first = discovery.get_job(1, ids[0], path)
    second = discovery.get_job(1, ids[1], path)

    discovery.delete_source(
        1, second["source_id"], 1, path,
    )

    remaining = discovery.get_job(1, first["id"], path)

    assert len(remaining["related_sources"]) == 2

    historical = next(
        item for item in remaining["related_sources"]
        if item["board"] == second["board"]
    )

    assert historical["saved"]
    assert historical["posting_url"] == URL
    assert historical["last_seen_at"] is None


def test_provenance_owner_isolation(
    authenticated_environment,
):
    import pytest

    _, _, _, path, _ = authenticated_environment

    ids = populate(path)

    with pytest.raises(discovery.SourceNotFound):
        discovery.get_job(2, ids[0], path)
