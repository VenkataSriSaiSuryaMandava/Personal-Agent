"""Security and identity tests for manual job import."""

import pytest

from aegis.services.job_import import recognize_job_url


IDENTIFIER = "12345678-1234-4321-9876-123456789abc"


@pytest.mark.parametrize(
    "url,provider,board,external_id",
    [
        (
            "https://boards.greenhouse.io/example/jobs/123",
            "greenhouse", "example", "123",
        ),
        (
            "https://job-boards.greenhouse.io/example/jobs/123?gh_src=test",
            "greenhouse", "example", "123",
        ),
        (
            f"https://jobs.lever.co/example/{IDENTIFIER}",
            "lever", "example", IDENTIFIER,
        ),
        (
            f"https://jobs.lever.co/example/{IDENTIFIER}/apply",
            "lever", "example", IDENTIFIER,
        ),
        (
            f"https://jobs.ashbyhq.com/example/{IDENTIFIER}",
            "ashby", "example", IDENTIFIER,
        ),
        (
            f"https://jobs.ashbyhq.com/example/{IDENTIFIER}/application",
            "ashby", "example", IDENTIFIER,
        ),
    ],
)
def test_supported_posting_identity(
    url, provider, board, external_id,
):
    target = recognize_job_url(url)

    assert target.supported
    assert target.original_url == url
    assert target.provider == provider
    assert target.board == board
    assert target.external_id == external_id


@pytest.mark.parametrize(
    "url",
    [
        "http://boards.greenhouse.io/example/jobs/123",
        "https://user:password@boards.greenhouse.io/example/jobs/123",
        "https://boards.greenhouse.io:443/example/jobs/123",
        "https://boards.greenhouse.io/example/jobs/123#fragment",
        "https://boards.greenhouse.io/example/jobs/123\n",
        "https://boards.greenhouse.io/example/jobs/123 ",
        "https://boards.greenhouse.io\\example/jobs/123",
        "https://",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "",
        "https://example.com/" + "a" * 2000,
    ],
)
def test_invalid_url_rejected(url):
    with pytest.raises(ValueError):
        recognize_job_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/123",
        "https://www.indeed.com/viewjob?jk=example",
        "https://example.com/careers/engineer",
        "https://boards.greenhouse.io.example.com/example/jobs/123",
        "https://boards.greenhouse.io/example/jobs/123/extra",
        "https://boards.greenhouse.io/example/jobs/not-numeric",
        "https://boards.greenhouse.io/example",
        "https://127.0.0.1/private",
        "https://169.254.169.254/latest/meta-data/",
        "https://localhost/private",
    ],
)
def test_unsupported_urls_never_resolve_provider(url):
    target = recognize_job_url(url)

    assert not target.supported
    assert target.provider is None
    assert target.board is None
    assert target.external_id is None
    assert target.original_url == url


def test_cached_import_resolution(authenticated_environment):
    from aegis.schemas.discovery import JobListing, JobSourceInput
    from aegis.services.job_import import resolve_cached_job
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    source = discovery.create_source(
        1,
        JobSourceInput(
            provider="greenhouse",
            board="synthetic-import",
            company="Synthetic Company",
        ),
        path,
    )

    url = (
        "https://boards.greenhouse.io/"
        "synthetic-import/jobs/123"
    )

    discovery.cache_snapshot(
        1,
        source["id"],
        source["revision"],
        [
            JobListing(
                external_id="123",
                title="Synthetic Engineer",
                posting_url=url,
                description="Synthetic Python requirements",
            ),
        ],
        path,
    )

    first = resolve_cached_job(1, url, path)

    assert first["result"] == "existing"
    assert first["original_url"] == url

    alternate = (
        "https://job-boards.greenhouse.io/"
        "synthetic-import/jobs/123?gh_src=fixture"
    )

    second = resolve_cached_job(1, alternate, path)

    assert second["result"] == "existing"
    assert second["original_url"] == alternate
    assert second["job"]["id"] == first["job"]["id"]

    saved = discovery.save_job(
        1, first["job"]["id"], path,
    )

    third = resolve_cached_job(1, alternate, path)

    assert third["job"]["application_id"] == (
        saved["application_id"]
    )

    with connect(path) as connection:
        assert connection.execute("""
            SELECT COUNT(*) FROM job_listings
            WHERE user_id = 1
        """).fetchone()[0] == 1

        assert connection.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 1

    # Another owner must not receive the cached job.
    isolated = resolve_cached_job(2, url, path)

    assert isolated["result"] == "retrieval_required"
    assert isolated["job"] is None


def test_uncached_supported_import(authenticated_environment):
    from aegis.services.job_import import resolve_cached_job

    _, _, _, path, _ = authenticated_environment

    result = resolve_cached_job(
        1,
        "https://boards.greenhouse.io/example/jobs/987",
        path,
    )

    assert result["result"] == "retrieval_required"
    assert result["provider"] == "greenhouse"
    assert result["external_id"] == "987"
    assert result["job"] is None


def test_unsupported_import_fallback(authenticated_environment):
    from aegis.services.job_import import resolve_cached_job

    _, _, _, path, _ = authenticated_environment

    url = "https://www.linkedin.com/jobs/view/123"

    result = resolve_cached_job(1, url, path)

    assert result["result"] == "retrieval_required"
    assert result["original_url"] == url
    assert result["job"] is None
    assert result["provider"] is None


def configured_import_source(path):
    from aegis.schemas.discovery import JobSourceInput
    from aegis.storage import discovery

    return discovery.create_source(
        1,
        JobSourceInput(
            provider="greenhouse",
            board="import-fixture",
            company="Synthetic Company",
        ),
        path,
    )


IMPORT_URL = (
    "https://boards.greenhouse.io/"
    "import-fixture/jobs/123"
)


def test_import_reuses_secure_refresh(
    authenticated_environment, monkeypatch,
):
    from aegis.schemas.discovery import JobListing
    from aegis.services import job_refresh
    from aegis.services.job_import import retrieve_import_job

    _, _, _, path, _ = authenticated_environment

    configured_import_source(path)

    calls = []

    def fetch(source):
        calls.append((source.provider, source.board))

        return [
            JobListing(
                external_id="123",
                title="Synthetic Engineer",
                location="San Francisco, CA",
                posting_url=IMPORT_URL,
                description="Synthetic engineering requirements",
            ),
        ]

    monkeypatch.setattr(job_refresh, "fetch_jobs", fetch)

    first = retrieve_import_job(
        1, IMPORT_URL, path,
        check_session=lambda: None,
    )

    assert first["result"] == "existing"
    assert first["refresh_result"] == "success"
    assert first["original_url"] == IMPORT_URL

    second = retrieve_import_job(
        1, IMPORT_URL, path,
        check_session=lambda: None,
    )

    assert second["job"]["id"] == first["job"]["id"]
    assert calls == [("greenhouse", "import-fixture")]


def test_import_without_configured_source(authenticated_environment, monkeypatch):
    from aegis.schemas.discovery import JobListing, JobSourceInput
    from aegis.services import job_fetcher
    from aegis.services.job_import import retrieve_import_job
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment
    calls = []
    def fetch(source):
        calls.append((source.provider, source.board))
        return [JobListing(external_id="123", title="Engineer", location="San Francisco, CA",
                           posting_url=IMPORT_URL, description="Python"),
                JobListing(external_id="456", title="Other", location="San Francisco, CA",
                           posting_url=IMPORT_URL.replace("123", "456"))]
    monkeypatch.setattr(job_fetcher, "fetch_jobs", fetch)
    before = discovery.list_sources(1, path)
    first = retrieve_import_job(1, IMPORT_URL, path, check_session=lambda: None)
    assert first["result"] == "imported" and first["created"]
    second = retrieve_import_job(1, IMPORT_URL, path, check_session=lambda: None)
    assert second["job"]["id"] == first["job"]["id"]
    assert calls == [("greenhouse", "import-fixture")]
    from aegis.services.career_intelligence import analyze_job
    assert analyze_job(1, first["job"]["id"], path)["company"] is None
    assert discovery.list_jobs(1, path)["jobs"][0]["id"] == first["job"]["id"]
    assert discovery.list_sources(1, path) == before
    with connect(path) as c:
        assert c.execute("SELECT COUNT(*) FROM job_listings").fetchone()[0] == 1
        assert c.execute("SELECT import_only FROM job_sources").fetchone()[0] == 1
    with pytest.raises(discovery.SourceNotFound):
        discovery.get_source(1, first["job"]["source_id"], path)
    promoted = discovery.create_source(1, JobSourceInput(provider="greenhouse",
        board="import-fixture", company="Confirmed company"), path)
    assert promoted["id"] == first["job"]["source_id"]
    assert discovery.get_job(1, first["job"]["id"], path)["company"] == "Confirmed company"


def test_import_guest_network_denied(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_refresh
    from aegis.services.job_import import retrieve_import_job

    _, _, _, path, _ = authenticated_environment

    configured_import_source(path)

    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "1")

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network retrieval")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", forbidden,
    )

    result = retrieve_import_job(
        1, IMPORT_URL, path,
        check_session=lambda: None,
    )

    assert result["result"] == "manual_required"
    assert result["reason"] == "owner_retrieval_required"


def test_import_emergency_stop(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_refresh
    from aegis.services.job_import import retrieve_import_job

    _, _, _, path, _ = authenticated_environment

    configured_import_source(path)

    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network retrieval")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", forbidden,
    )

    with pytest.raises(job_refresh.DiscoveryStopped):
        retrieve_import_job(
            1, IMPORT_URL, path,
            check_session=lambda: None,
        )


def test_import_posting_not_found(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_refresh
    from aegis.services.job_import import retrieve_import_job

    _, _, _, path, _ = authenticated_environment

    configured_import_source(path)

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", lambda source: [],
    )

    result = retrieve_import_job(
        1, IMPORT_URL, path,
        check_session=lambda: None,
    )

    assert result["result"] == "manual_required"
    assert result["reason"] == "posting_not_found"
    assert result["original_url"] == IMPORT_URL



def test_unknown_domain_web_import(
    authenticated_environment, monkeypatch,
):
    from aegis.services import public_job_page
    from aegis.services.job_import import retrieve_import_job
    from aegis.storage.discovery import save_job

    _, _, _, path, _ = authenticated_environment

    calls = []

    def fetch(url, *, check_permission):
        check_permission()
        calls.append(url)

        return {
            "title": "Software Engineer",
            "company": "Example Employer",
            "description": "Develop and maintain software.",
            "location": "Seattle, WA, US",
            "employment_type": "FULL_TIME",
            "work_mode": "unknown",
        }

    monkeypatch.setattr(
        public_job_page,
        "retrieve_bounded",
        fetch,
    )

    url = "https://careers.example.com/jobs/123"

    first = retrieve_import_job(
        1, url, path,
        check_session=lambda: None,
    )

    assert first["result"] == "imported"
    assert first["job"]["board"] == "web-imports"
    assert first["job"]["import_origin"] == "web"
    assert first["job"]["company"] == "Example Employer"
    assert first["job"]["location"] == "Seattle, WA, US"
    assert first["job"]["posting_url"] == url

    second = retrieve_import_job(
        1, url, path,
        check_session=lambda: None,
    )

    assert second["result"] == "existing"
    assert second["job"]["id"] == first["job"]["id"]
    assert calls == [url]

    save_job(1, first["job"]["id"], path)


def test_amazon_url_aliases_reuse_listing_and_application(
    authenticated_environment, monkeypatch,
):
    from aegis.services import public_job_page

    client, _, _, _, _ = authenticated_environment
    calls = []

    def fetch(url, *, check_permission):
        check_permission()
        calls.append(url)
        return {
            "title": "Synthetic Engineer", "company": "Amazon",
            "description": "Develop and maintain software.", "location": "Seattle, WA",
            "employment_type": "", "work_mode": "unknown",
        }

    monkeypatch.setattr(public_job_page, "retrieve_bounded", fetch)
    api = "/api/v1/career"
    canonical = "https://www.amazon.jobs/en/jobs/123/synthetic-engineer"
    alias = "https://amazon.jobs/en-US/jobs/123/renamed-role/?source=qa"
    first = client.post(api + "/import", json={"action": "retrieve", "original_url": canonical}).json()["job"]
    saved = client.post(api + "/job", json={"id": first["id"]}).json()
    result = client.post(api + "/import", json={"action": "retrieve", "original_url": alias}).json()
    assert result["result"] == "existing"
    assert result["job"]["id"] == first["id"]
    assert result["job"]["application_id"] == saved["application_id"]
    assert result["job"]["import_origin"] == "web"
    assert {item["original_url"] for item in result["job"]["imported_references"]} == {canonical, alias}
    other = "https://www.amazon.jobs/en/jobs/1234/synthetic-engineer"
    assert client.post(api + "/import", json={"action": "retrieve", "original_url": other}).json()["result"] == "imported"
    assert calls == [canonical, other]


def test_unknown_domain_guest_denied(
    authenticated_environment, monkeypatch,
):
    from aegis.services import public_job_page
    from aegis.services.job_import import retrieve_import_job

    _, _, _, path, _ = authenticated_environment

    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "1")

    def forbidden(*args, **kwargs):
        pytest.fail("Guest attempted external retrieval")

    monkeypatch.setattr(
        public_job_page,
        "retrieve_bounded",
        forbidden,
    )

    result = retrieve_import_job(
        1,
        "https://careers.example.com/jobs/123",
        path,
        check_session=lambda: None,
    )

    assert result["reason"] == "owner_retrieval_required"



def manual_fixture():
    from aegis.schemas.discovery import ManualJobInput

    return ManualJobInput(
        original_url="https://www.linkedin.com/jobs/view/123",
        title="Synthetic Software Engineer",
        company="Synthetic Company",
        description="Required: Python and SQL.",
        location="California",
        work_mode="remote",
        employment_type="Full time",
    )


def test_persistent_manual_import(authenticated_environment):
    from aegis.services.job_import import (
        create_manual_job,
        resolve_cached_job,
    )
    from aegis.services.career_intelligence import analyze_job
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    request = manual_fixture()

    result = create_manual_job(1, request, path)

    assert result["created"]
    job = result["job"]

    assert job["provider"] == "manual"
    assert job["description"] == request.description
    assert job["company"] == request.company
    assert job["posting_url"] == request.original_url
    assert job["apply_url"] == ""
    assert job["published_at"] is None
    assert job["stale"]

    # Internal imports are not configurable network boards.
    assert discovery.list_sources(1, path) == []

    with pytest.raises(discovery.SourceNotFound):
        discovery.get_source(1, job["source_id"], path)

    with pytest.raises(discovery.SourceNotFound):
        discovery.delete_source(
            1, job["source_id"], 1, path,
        )

    with pytest.raises(discovery.SourceConflict):
        discovery.cache_snapshot(
            1, job["source_id"], 1, [], path,
        )

    assert discovery.list_jobs(
        1, path, provider="manual",
    )["jobs"][0]["id"] == job["id"]

    analysis = analyze_job(1, job["id"], path)

    assert analysis["job_id"] == job["id"]
    assert analysis["company"] is None

    assert any(
        warning["code"] == "manual_import"
        for warning in analysis["listing_review"]["indicators"]
    )

    repeated = create_manual_job(1, request, path)

    assert not repeated["created"]
    assert repeated["job"]["id"] == job["id"]

    resolved = resolve_cached_job(
        1, request.original_url, path,
    )

    assert resolved["job"]["id"] == job["id"]

    isolated = resolve_cached_job(
        2, request.original_url, path,
    )

    assert isolated["job"] is None


def test_manual_job_application_association(
    authenticated_environment,
):
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    job = create_manual_job(
        1, manual_fixture(), path,
    )["job"]

    first = discovery.save_job(1, job["id"], path)
    second = discovery.save_job(1, job["id"], path)

    assert first["created"]
    assert not second["created"]
    assert first["application_id"] == second["application_id"]

    with connect(path) as connection:
        link = connection.execute("""
            SELECT provider, posting_url
            FROM job_application_links
            WHERE user_id = 1 AND application_id = ?
        """, (first["application_id"],)).fetchone()

        assert link["provider"] == "manual"
        assert link["posting_url"] == job["posting_url"]

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_manual_import_preserves_existing_provider_job(
    authenticated_environment,
):
    from aegis.services.job_import import create_manual_job
    from aegis.schemas.discovery import JobListing
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider title",
                posting_url=IMPORT_URL,
                description="Original provider description",
            ),
        ],
        path,
    )

    request = manual_fixture().model_copy(
        update={"original_url": IMPORT_URL},
    )

    result = create_manual_job(1, request, path)

    assert not result["created"]
    assert result["job"]["provider"] == "greenhouse"
    assert result["job"]["title"] == "Provider title"
    assert result["job"]["description"] == (
        "Original provider description"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost/private",
        "https://127.0.0.1/private",
        "https://169.254.169.254/latest/meta-data/",
        "https://a.internal/private",
        "https://example.com//private",
        "https://user@example.com/jobs/123",
        "https://example.com:443/jobs/123",
    ],
)
def test_invalid_manual_reference(url):
    from aegis.services.job_import import (
        validate_manual_reference,
    )

    with pytest.raises(ValueError):
        validate_manual_reference(url)


def test_manual_import_capacity(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_import
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    monkeypatch.setattr(
        job_import, "MAX_MANUAL_IMPORTS", 1,
    )

    request = manual_fixture()

    job_import.create_manual_job(1, request, path)

    with pytest.raises(discovery.SourceConflict):
        job_import.create_manual_job(
            1,
            request.model_copy(update={
                "original_url":
                    "https://www.linkedin.com/jobs/view/456",
            }),
            path,
        )


def test_import_api_manual_roundtrip(
    authenticated_environment,
):
    client, _, _, path, _ = authenticated_environment

    manual = manual_fixture().model_dump()

    payload = {
        "action": "manual",
        "original_url": manual["original_url"],
        "manual": manual,
    }

    response = client.post(
        "/api/v1/career/import", json=payload,
    )

    assert response.status_code == 200
    result = response.json()

    assert result["created"]
    assert result["job"]["provider"] == "manual"

    identifier = result["job"]["id"]

    repeated = client.post(
        "/api/v1/career/import", json=payload,
    )

    assert repeated.status_code == 200
    assert not repeated.json()["created"]
    assert repeated.json()["job"]["id"] == identifier

    resolved = client.post(
        "/api/v1/career/import",
        json={
            "action": "resolve",
            "original_url": manual["original_url"],
        },
    )

    assert resolved.status_code == 200
    assert resolved.json()["job"]["id"] == identifier

    listing = client.get(
        "/api/v1/career/jobs",
        params={"provider": "manual"},
    )

    assert listing.status_code == 200
    assert listing.json()["jobs"][0]["id"] == identifier


@pytest.mark.parametrize(
    "payload",
    [
        {
            "action": "execute",
            "original_url": "https://example.com/job/123",
        },
        {
            "action": "resolve",
            "original_url": "https://localhost/private",
        },
        {
            "action": "resolve",
            "original_url": "https://example.com/job/123",
            "owner_authorized": True,
        },
        {
            "action": "manual",
            "original_url": "https://example.com/job/123",
        },
        {
            "action": "manual",
            "original_url": "https://example.com/job/123",
            "manual": {
                "original_url":
                    "https://example.com/job/456",
                "title": "Synthetic Engineer",
                "company": "Synthetic Company",
                "description": "Python required",
            },
        },
    ],
)
def test_import_api_rejects_invalid_requests(
    authenticated_environment, payload,
):
    client, _, _, path, _ = authenticated_environment

    response = client.post(
        "/api/v1/career/import", json=payload,
    )

    assert response.status_code == 422


def test_import_api_guest_local_storage(
    authenticated_environment, monkeypatch,
):
    client, _, _, path, _ = authenticated_environment

    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "1")

    manual = manual_fixture().model_dump()

    response = client.post(
        "/api/v1/career/import",
        json={
            "action": "manual",
            "original_url": manual["original_url"],
            "manual": manual,
        },
    )

    assert response.status_code == 200
    assert response.json()["job"]["provider"] == "manual"


def test_import_api_large_description(
    authenticated_environment,
):
    client, _, _, path, _ = authenticated_environment

    manual = manual_fixture().model_dump()

    manual["description"] = (
        "Synthetic engineering requirements. " * 500
    )

    response = client.post(
        "/api/v1/career/import",
        json={
            "action": "manual",
            "original_url": manual["original_url"],
            "manual": manual,
        },
    )

    assert response.status_code == 200
    assert response.json()["job"]["description"] == (
        manual["description"].strip()
    )


def test_import_api_rejects_query(
    authenticated_environment,
):
    client, _, _, path, _ = authenticated_environment

    response = client.post(
        "/api/v1/career/import?unexpected=true",
        json={
            "action": "resolve",
            "original_url": "https://example.com/job/123",
        },
    )

    assert response.status_code == 422


def test_import_api_guest_retrieval_restricted(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_refresh

    client, _, _, path, _ = authenticated_environment

    configured_import_source(path)

    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "1")

    def forbidden(*args, **kwargs):
        pytest.fail("Guest import attempted network access")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", forbidden,
    )

    response = client.post(
        "/api/v1/career/import",
        json={
            "action": "retrieve",
            "original_url": IMPORT_URL,
        },
    )

    assert response.status_code == 200
    assert response.json()["result"] == "manual_required"
    assert response.json()["reason"] == (
        "owner_retrieval_required"
    )


def test_manual_import_combined_storage_limit(
    authenticated_environment, monkeypatch,
):
    from aegis.schemas import discovery as contracts
    from aegis.services import job_import
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    monkeypatch.setattr(
        contracts, "MAX_CACHE_BYTES", 1,
    )

    with pytest.raises(discovery.SourceConflict):
        job_import.create_manual_job(
            1, manual_fixture(), path,
        )

    with connect(path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM job_listings"
        ).fetchone()[0] == 0

        assert connection.execute("""
            SELECT COUNT(*) FROM job_sources
            WHERE provider = 'manual'
        """).fetchone()[0] == 0


def test_manual_import_original_provenance(
    authenticated_environment,
):
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    job = create_manual_job(
        1, manual_fixture(), path,
    )["job"]

    assert len(job["related_sources"]) == 1

    reference = job["related_sources"][0]

    assert reference["provider"] == "manual"
    assert reference["posting_url"] == job["posting_url"]
    assert not reference["saved"]

    discovery.save_job(1, job["id"], path)

    updated = discovery.get_job(
        1, job["id"], path,
    )

    reference = updated["related_sources"][0]

    assert reference["saved"]
    assert reference["saved_posting_url"] == (
        job["posting_url"]
    )


def test_manual_source_does_not_consume_board_quota(
    authenticated_environment, monkeypatch,
):
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    monkeypatch.setattr(discovery, "MAX_SOURCES", 1)

    create_manual_job(
        1, manual_fixture(), path,
    )

    source = configured_import_source(path)

    assert source["provider"] == "greenhouse"
    assert len(discovery.list_sources(1, path)) == 1


def test_manual_edit_preserves_application(
    authenticated_environment,
):
    from aegis.schemas.discovery import ManualJobAction
    from aegis.services.job_import import (
        create_manual_job,
        manage_manual_job,
    )
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    original = manual_fixture()

    job = create_manual_job(
        1, original, path,
    )["job"]

    saved = discovery.save_job(1, job["id"], path)

    action = ManualJobAction(
        id=job["id"],
        action="update",
        expected_token=job["edit_token"],
        manual=original.model_copy(update={
            "title": "Updated synthetic engineer",
            "description": "Updated Python requirements.",
        }),
    )

    updated = manage_manual_job(
        1, action, path,
    )["job"]

    assert updated["id"] == job["id"]
    assert updated["title"] == "Updated synthetic engineer"
    assert updated["application_id"] == (
        saved["application_id"]
    )
    assert updated["posting_url"] == job["posting_url"]
    assert updated["edit_token"] != job["edit_token"]

    with pytest.raises(discovery.SourceConflict):
        manage_manual_job(1, action, path)

    with pytest.raises(discovery.SourceNotFound):
        manage_manual_job(2, action, path)


def test_manual_delete_preserves_saved_application(
    authenticated_environment,
):
    from aegis.schemas.discovery import ManualJobAction
    from aegis.services.job_import import (
        create_manual_job,
        manage_manual_job,
    )
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    job = create_manual_job(
        1, manual_fixture(), path,
    )["job"]

    saved = discovery.save_job(1, job["id"], path)

    with connect(path) as connection:
        before = connection.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],)).fetchone()

        before = tuple(before)

    result = manage_manual_job(
        1,
        ManualJobAction(
            id=job["id"],
            action="delete",
            expected_token=job["edit_token"],
        ),
        path,
    )

    assert result["deleted"]

    with pytest.raises(discovery.SourceNotFound):
        discovery.get_job(1, job["id"], path)

    with connect(path) as connection:
        after = connection.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],)).fetchone()

        assert tuple(after) == before

        assert connection.execute("""
            SELECT posting_url
            FROM job_application_links
            WHERE user_id = 1 AND application_id = ?
        """, (
            saved["application_id"],
        )).fetchone()[0] == job["posting_url"]

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_manual_original_url_cannot_be_overwritten(
    authenticated_environment,
):
    from aegis.schemas.discovery import ManualJobAction
    from aegis.services.job_import import (
        create_manual_job,
        manage_manual_job,
    )

    _, _, _, path, _ = authenticated_environment

    original = manual_fixture()

    job = create_manual_job(
        1, original, path,
    )["job"]

    with pytest.raises(ValueError):
        manage_manual_job(
            1,
            ManualJobAction(
                id=job["id"],
                action="update",
                expected_token=job["edit_token"],
                manual=original.model_copy(update={
                    "original_url":
                        "https://example.com/jobs/456",
                }),
            ),
            path,
        )


def test_manual_management_rejects_provider_listing(
    authenticated_environment,
):
    from aegis.schemas.discovery import (
        ManualJobAction,
        JobListing,
    )
    from aegis.services.job_import import manage_manual_job
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider fixture",
                posting_url=IMPORT_URL,
            ),
        ],
        path,
    )

    job = discovery.list_jobs(1, path)["jobs"][0]

    with pytest.raises(discovery.SourceNotFound):
        manage_manual_job(
            1,
            ManualJobAction(
                id=job["id"],
                action="delete",
                expected_token="0" * 64,
            ),
            path,
        )


def test_manual_management_api(
    authenticated_environment,
):
    client, _, _, path, _ = authenticated_environment

    from aegis.services.job_import import create_manual_job

    original = manual_fixture()

    job = create_manual_job(
        1, original, path,
    )["job"]

    payload = {
        "id": job["id"],
        "action": "update",
        "expected_token": job["edit_token"],
        "manual": original.model_copy(update={
            "title": "Edited API fixture",
        }).model_dump(),
    }

    response = client.post(
        "/api/v1/career/import/manage",
        json=payload,
    )

    assert response.status_code == 200

    updated = response.json()["job"]

    assert updated["title"] == "Edited API fixture"

    stale = client.post(
        "/api/v1/career/import/manage",
        json=payload,
    )

    assert stale.status_code == 409

    response = client.post(
        "/api/v1/career/import/manage",
        json={
            "id": job["id"],
            "action": "delete",
            "expected_token": updated["edit_token"],
        },
    )

    assert response.status_code == 200
    assert response.json()["deleted"]


def test_manual_edit_storage_limit_rolls_back(
    authenticated_environment, monkeypatch,
):
    from aegis.schemas.discovery import ManualJobAction
    from aegis.services import job_import
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    original = manual_fixture()

    job = job_import.create_manual_job(
        1, original, path,
    )["job"]

    monkeypatch.setattr(
        job_import,
        "MAX_MANUAL_IMPORT_BYTES",
        1,
    )

    with pytest.raises(discovery.SourceConflict):
        job_import.manage_manual_job(
            1,
            ManualJobAction(
                id=job["id"],
                action="update",
                expected_token=job["edit_token"],
                manual=original.model_copy(update={
                    "description": "Replacement description",
                }),
            ),
            path,
        )

    unchanged = discovery.get_job(
        1, job["id"], path,
    )

    assert unchanged["description"] == original.description
    assert unchanged["edit_token"] == job["edit_token"]


def test_alternate_url_persistence(
    authenticated_environment,
):
    from aegis.schemas.discovery import JobListing
    from aegis.storage import discovery
    from aegis.storage.database import connect

    client, _, _, path, _ = authenticated_environment

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Synthetic engineer",
                posting_url=IMPORT_URL,
                description="Original synthetic description",
            ),
        ],
        path,
    )

    alternate = (
        "https://job-boards.greenhouse.io/"
        "import-fixture/jobs/123?gh_src=fixture"
    )

    for url in (IMPORT_URL, alternate, alternate):
        response = client.post(
            "/api/v1/career/import",
            json={
                "action": "resolve",
                "original_url": url,
            },
        )

        assert response.status_code == 200

    job = response.json()["job"]

    assert job["posting_url"] == IMPORT_URL

    assert {
        item["original_url"]
        for item in job["imported_references"]
    } == {IMPORT_URL, alternate}

    saved = discovery.save_job(1, job["id"], path)

    discovery.delete_source(
        1, source["id"], source["revision"], path,
    )

    with connect(path) as connection:
        assert connection.execute("""
            SELECT COUNT(*) FROM job_import_references
            WHERE user_id = 1
        """).fetchone()[0] == 2

        assert connection.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (
            saved["application_id"],
        )).fetchone()[0] == 1

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    replacement = configured_import_source(path)

    discovery.cache_snapshot(
        1, replacement["id"], replacement["revision"],
        [
            JobListing(
                external_id="123",
                title="Synthetic engineer",
                posting_url=IMPORT_URL,
            ),
        ],
        path,
    )

    restored = discovery.list_jobs(
        1, path,
    )["jobs"][0]

    detail = discovery.get_job(
        1, restored["id"], path,
    )

    assert detail["application_id"] == (
        saved["application_id"]
    )

    assert {
        item["original_url"]
        for item in detail["imported_references"]
    } == {IMPORT_URL, alternate}


def test_import_reference_rejects_unrelated_url(
    authenticated_environment,
):
    from aegis.services.job_import import (
        create_manual_job,
        remember_import_reference,
    )
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    job = create_manual_job(
        1, manual_fixture(), path,
    )["job"]

    with pytest.raises(discovery.SourceConflict):
        remember_import_reference(
            1, job["id"],
            "https://example.com/jobs/999",
            path,
        )

    with pytest.raises(discovery.SourceNotFound):
        remember_import_reference(
            2, job["id"], job["posting_url"], path,
        )


def test_import_reference_capacity(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_import
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    manual = manual_fixture().model_copy(
        update={"original_url": IMPORT_URL},
    )

    job = job_import.create_manual_job(
        1, manual, path,
    )["job"]

    monkeypatch.setattr(
        job_import, "MAX_REFERENCES_PER_IDENTITY", 1,
    )

    for _ in range(2):
        job_import.remember_import_reference(
            1, job["id"], IMPORT_URL, path,
        )

    with pytest.raises(discovery.SourceConflict):
        job_import.remember_import_reference(
            1,
            job["id"],
            IMPORT_URL + "?source=fixture",
            path,
        )


@pytest.mark.parametrize("saved", [False, True])
def test_manual_reference_removal_policy(
    authenticated_environment, saved,
):
    from aegis.schemas.discovery import ManualJobAction
    from aegis.services.job_import import (
        create_manual_job,
        manage_manual_job,
        remember_import_reference,
    )
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    job = create_manual_job(
        1, manual_fixture(), path,
    )["job"]

    job = remember_import_reference(
        1, job["id"], job["posting_url"], path,
    )

    if saved:
        discovery.save_job(1, job["id"], path)

    manage_manual_job(
        1,
        ManualJobAction(
            id=job["id"],
            action="delete",
            expected_token=job["edit_token"],
        ),
        path,
    )

    with connect(path) as connection:
        count = connection.execute("""
            SELECT COUNT(*) FROM job_import_references
            WHERE user_id = 1
        """).fetchone()[0]

        assert count == int(saved)


def test_manual_alternate_urls_reuse_listing(
    authenticated_environment,
):
    from aegis.services.job_import import (
        create_manual_job,
        resolve_cached_job,
    )

    _, _, _, path, _ = authenticated_environment

    request = manual_fixture().model_copy(
        update={"original_url": IMPORT_URL},
    )

    first = create_manual_job(1, request, path)

    alternate = (
        "https://job-boards.greenhouse.io/"
        "import-fixture/jobs/123?gh_src=fixture"
    )

    resolved = resolve_cached_job(
        1, alternate, path,
    )

    assert resolved["job"]["id"] == first["job"]["id"]

    second = create_manual_job(
        1,
        request.model_copy(update={
            "original_url": alternate,
            "description": "Different synthetic text",
        }),
        path,
    )

    assert not second["created"]
    assert second["job"]["id"] == first["job"]["id"]

    assert second["job"]["description"] == (
        request.description
    )

    assert second["job"]["posting_url"] == IMPORT_URL

    assert {
        item["original_url"]
        for item in second["job"]["imported_references"]
    } == {IMPORT_URL, alternate}


def test_manual_then_provider_resolution(
    authenticated_environment,
):
    from aegis.schemas.discovery import JobListing
    from aegis.services.job_import import (
        create_manual_job,
        resolve_cached_job,
    )
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    manual = manual_fixture().model_copy(
        update={"original_url": IMPORT_URL},
    )

    first = create_manual_job(
        1, manual, path,
    )["job"]

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider engineer",
                posting_url=(
                    "https://job-boards.greenhouse.io/"
                    "import-fixture/jobs/123"
                ),
                description="Provider description",
            ),
        ],
        path,
    )

    resolved = resolve_cached_job(
        1, IMPORT_URL, path,
    )

    assert resolved["job"]["id"] == first["id"]
    assert resolved["job"]["description"] == (
        manual.description
    )

    provider = discovery.list_jobs(
        1, path, provider="greenhouse",
    )["jobs"][0]

    assert provider["id"] != first["id"]

    assert discovery.get_job(
        1, provider["id"], path,
    )["description"] == "Provider description"


def test_manual_import_reference_failure_is_atomic(
    authenticated_environment, monkeypatch,
):
    from aegis.services import job_import
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    monkeypatch.setattr(
        job_import, "MAX_IMPORT_REFERENCES", 0,
    )

    with pytest.raises(discovery.SourceConflict):
        job_import.create_manual_job(
            1, manual_fixture(), path,
        )

    with connect(path) as connection:
        for table in (
            "job_listings",
            "job_sources",
            "job_import_references",
        ):
            assert connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0] == 0


def test_manual_import_distinct_provider_identities(
    authenticated_environment,
):
    from aegis.services.job_import import create_manual_job

    _, _, _, path, _ = authenticated_environment

    request = manual_fixture().model_copy(
        update={"original_url": IMPORT_URL},
    )

    first = create_manual_job(1, request, path)

    second = create_manual_job(
        1,
        request.model_copy(update={
            "original_url": IMPORT_URL.replace(
                "/123", "/456",
            ),
        }),
        path,
    )

    assert first["created"]
    assert second["created"]
    assert first["job"]["id"] != second["job"]["id"]


@pytest.mark.parametrize("manual_first", [True, False])
def test_manual_and_provider_share_application(
    authenticated_environment, manual_first,
):
    from aegis.schemas.discovery import JobListing
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    manual = create_manual_job(
        1,
        manual_fixture().model_copy(update={
            "original_url": IMPORT_URL,
        }),
        path,
    )["job"]

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider engineer",
                posting_url=(
                    "https://job-boards.greenhouse.io/"
                    "import-fixture/jobs/123"
                ),
                description="Provider description",
            ),
        ],
        path,
    )

    provider = discovery.list_jobs(
        1, path, provider="greenhouse",
    )["jobs"][0]

    first, second = (
        (manual, provider)
        if manual_first
        else (provider, manual)
    )

    saved = discovery.save_job(
        1, first["id"], path,
    )

    assert saved["created"]

    with connect(path) as connection:
        before = tuple(connection.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],)).fetchone())

    repeated = discovery.save_job(
        1, second["id"], path,
    )

    assert not repeated["created"]
    assert repeated["application_id"] == (
        saved["application_id"]
    )

    for job in (manual, provider):
        detail = discovery.get_job(
            1, job["id"], path,
        )

        assert detail["application_id"] == (
            saved["application_id"]
        )

    with connect(path) as connection:
        assert connection.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 1

        after = tuple(connection.execute("""
            SELECT * FROM workspace_records
            WHERE user_id = 1 AND id = ?
        """, (saved["application_id"],)).fetchone())

        assert before == after

        assert connection.execute("""
            SELECT COUNT(*) FROM job_application_links
            WHERE user_id = 1 AND application_id = ?
        """, (saved["application_id"],)).fetchone()[0] == 2

        assert connection.execute("""
            SELECT COUNT(*) FROM job_listings
            WHERE user_id = 1
        """).fetchone()[0] == 2

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_provider_reuses_removed_manual_application(
    authenticated_environment,
):
    from aegis.schemas.discovery import (
        JobListing,
        ManualJobAction,
    )
    from aegis.services.job_import import (
        create_manual_job,
        manage_manual_job,
    )
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    manual = create_manual_job(
        1,
        manual_fixture().model_copy(update={
            "original_url": IMPORT_URL,
        }),
        path,
    )["job"]

    saved = discovery.save_job(
        1, manual["id"], path,
    )

    manage_manual_job(
        1,
        ManualJobAction(
            id=manual["id"],
            action="delete",
            expected_token=manual["edit_token"],
        ),
        path,
    )

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider engineer",
                posting_url=(
                    "https://job-boards.greenhouse.io/"
                    "import-fixture/jobs/123"
                ),
            ),
        ],
        path,
    )

    provider = discovery.list_jobs(
        1, path, provider="greenhouse",
    )["jobs"][0]

    repeated = discovery.save_job(
        1, provider["id"], path,
    )

    assert not repeated["created"]
    assert repeated["application_id"] == (
        saved["application_id"]
    )


def test_manual_reuses_removed_provider_application(
    authenticated_environment,
):
    from aegis.schemas.discovery import JobListing
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider engineer",
                posting_url=IMPORT_URL,
            ),
        ],
        path,
    )

    provider = discovery.list_jobs(
        1, path,
    )["jobs"][0]

    saved = discovery.save_job(
        1, provider["id"], path,
    )

    discovery.delete_source(
        1, source["id"], source["revision"], path,
    )

    manual = create_manual_job(
        1,
        manual_fixture().model_copy(update={
            "original_url": (
                "https://job-boards.greenhouse.io/"
                "import-fixture/jobs/123"
            ),
        }),
        path,
    )["job"]

    repeated = discovery.save_job(
        1, manual["id"], path,
    )

    assert not repeated["created"]
    assert repeated["application_id"] == (
        saved["application_id"]
    )


def test_discover_groups_manual_and_provider(
    authenticated_environment,
):
    from aegis.schemas.discovery import JobListing
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery

    _, _, _, path, _ = authenticated_environment

    manual = create_manual_job(
        1,
        manual_fixture().model_copy(update={
            "original_url": IMPORT_URL,
        }),
        path,
    )["job"]

    source = configured_import_source(path)

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="123",
                title="Provider engineer",
                posting_url=(
                    "https://job-boards.greenhouse.io/"
                    "import-fixture/jobs/123"
                ),
                description="Provider requirements",
            ),
            JobListing(
                external_id="456",
                title="Independent engineer",
                posting_url=IMPORT_URL.replace(
                    "/123", "/456",
                ),
            ),
        ],
        path,
    )

    jobs = discovery.list_jobs(1, path)["jobs"]

    assert len(jobs) == 2

    grouped = next(
        job for job in jobs
        if job["matching_source_count"] == 2
    )

    assert grouped["id"] == manual["id"]
    assert not grouped["association_conflict"]

    assert len(discovery.list_jobs(
        1, path, provider="greenhouse",
    )["jobs"]) == 2

    assert len(discovery.list_jobs(
        1, path, provider="manual",
    )["jobs"]) == 1

    detail = discovery.get_job(
        1, grouped["id"], path,
    )

    assert {
        item["provider"]
        for item in detail["related_sources"]
    } == {"manual", "greenhouse"}

    for item in detail["related_sources"]:
        original = discovery.get_job(
            1, item["listing_id"], path,
        )

        assert original["provider"] == item["provider"]

    # Pagination must operate on grouped opportunities.
    first = discovery.list_jobs(
        1, path, limit=1,
    )

    assert first["next_offset"] == 1

    second = discovery.list_jobs(
        1, path, limit=1, offset=1,
    )

    assert second["next_offset"] is None

    assert first["jobs"][0]["id"] != (
        second["jobs"][0]["id"]
    )

    assert discovery.list_jobs(
        2, path,
    )["jobs"] == []


def test_discover_conflicting_applications_stay_separate(
    authenticated_environment,
):
    from aegis.schemas.discovery import JobListing
    from aegis.services.job_import import create_manual_job
    from aegis.storage import discovery
    from aegis.storage.database import connect

    _, _, _, path, _ = authenticated_environment

    manual = create_manual_job(
        1,
        manual_fixture().model_copy(update={
            "original_url": IMPORT_URL,
        }),
        path,
    )["job"]

    first = discovery.save_job(
        1, manual["id"], path,
    )

    source = configured_import_source(path)

    unrelated_url = IMPORT_URL.replace("/123", "/456")

    discovery.cache_snapshot(
        1, source["id"], source["revision"],
        [
            JobListing(
                external_id="456",
                title="Independent fixture",
                posting_url=unrelated_url,
            ),
        ],
        path,
    )

    independent = discovery.list_jobs(
        1, path, provider="greenhouse",
    )["jobs"][0]

    second = discovery.save_job(
        1, independent["id"], path,
    )

    assert first["application_id"] != (
        second["application_id"]
    )

    provider_url = (
        "https://job-boards.greenhouse.io/"
        "import-fixture/jobs/123"
    )

    # Simulate historical conflicting associations
    # using the isolated regression database only.
    with connect(path) as connection:
        connection.execute("""
            UPDATE job_listings
            SET external_id = '123',
                posting_url = ?
            WHERE user_id = 1 AND id = ?
        """, (provider_url, independent["id"]))

        connection.execute("""
            UPDATE job_application_links
            SET external_id = '123',
                posting_url = ?
            WHERE user_id = 1
                AND application_id = ?
                AND provider = 'greenhouse'
        """, (
            provider_url,
            second["application_id"],
        ))

    jobs = discovery.list_jobs(1, path)["jobs"]

    assert len(jobs) == 2
    assert all(
        item["association_conflict"]
        for item in jobs
    )

    for provider in ("manual", "greenhouse"):
        filtered = discovery.list_jobs(
            1, path, provider=provider,
        )["jobs"]

        assert len(filtered) == 1
        assert filtered[0]["association_conflict"]

        detail = discovery.get_job(
            1, filtered[0]["id"], path,
        )

        assert detail["association_conflict"]


    assert {
        item["application_id"] for item in jobs
    } == {
        first["application_id"],
        second["application_id"],
    }

    with pytest.raises(discovery.SourceConflict):
        discovery.save_job(
            1, manual["id"], path,
        )

    with connect(path) as connection:
        assert connection.execute("""
            SELECT COUNT(*) FROM workspace_records
            WHERE user_id = 1 AND workspace = 'jobs'
        """).fetchone()[0] == 2

        assert not connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()


def test_web_redirect_persists_submitted_and_final_url(authenticated_environment, monkeypatch):
    from aegis.services import public_job_page

    client, _, _, _, _ = authenticated_environment
    short = "https://unfamiliar.example/?jobId=71"
    final = "https://different-employer.example/positions/71?locale=en"
    calls = []

    def retrieve(url, *, check_permission):
        check_permission()
        calls.append(url)
        return {"title": "Synthetic job", "company": "Synthetic Employer",
                "description": "Responsibilities and requirements for the synthetic job.",
                "location": "", "work_mode": "unknown", "employment_type": "", "final_url": final}

    monkeypatch.setattr(public_job_page, "retrieve_bounded", retrieve)
    endpoint = "/api/v1/career/import"
    first = client.post(endpoint, json={"action": "retrieve", "original_url": short})
    assert first.status_code == 200
    job = first.json()["job"]
    assert job["posting_url"] == final
    assert [entry["original_url"] for entry in job["imported_references"]] == [short]
    for url in (short, final):
        response = client.post(endpoint, json={"action": "retrieve", "original_url": url})
        assert response.status_code == 200
        assert response.json()["job"]["id"] == job["id"]
    assert calls == [short]

def test_google_public_posting_normalizes_only_recognized_locators():
    from aegis.services.web_job_import import google_public_posting

    posting = "99666669294494406-software-engineer"
    public = f"https://www.google.com/about/careers/applications/jobs/results/{posting}"
    account = f"https://www.google.com/about/careers/applications/u/0/jobs/results/{posting}?q=private"
    assert google_public_posting(account) == ("99666669294494406", public)
    assert google_public_posting("https://accounts.google.com/jobs/results/" + posting) is None
    assert google_public_posting(public + "/apply") is None
