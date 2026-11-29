"""Marketplace normalization and persistent security checks."""

import json

import pytest

from aegis.schemas.discovery import JobSourceInput
from aegis.services.job_adapters import (
    normalize_response,
    safe_link,
    SourceResponseRejected,
)
from aegis.services.job_provider_registry import (
    resolve_provider,
)
from aegis.services import job_refresh
from aegis.storage import discovery
from aegis.storage import provider_throttle


SOURCE = JobSourceInput(
    provider="jobicy",
    board="remote",
    company="Jobicy",
)

LISTING = {
    "id": 12345,
    "companyName": "Synthetic Startup",
    "jobTitle": "Software Engineer",
    "jobGeo": "USA",
    "jobIndustry": ["Engineering"],
    "jobType": ["full-time"],
    "jobDescription": (
        "<p>Python and SQL</p>"
        "<script>unsafe()</script>"
    ),
    "url": "https://jobicy.com/jobs/12345-engineer",
    "pubDate": "2026-11-01T12:00:00Z",
}


def parse(rows):
    return normalize_response(
        SOURCE,
        json.dumps({
            "success": True,
            "statusCode": 200,
            "jobCount": len(rows),
            "jobs": rows,
        }).encode(),
    )


def test_marketplace_normalization():
    job = parse([LISTING])[0]

    assert job.external_id == "12345"
    assert job.employer_name == "Synthetic Startup"
    assert job.location == "USA"
    assert job.work_mode == "remote"
    assert job.employment_type == "full-time"
    assert job.description == "Python and SQL"
    assert job.published_at is not None


def test_missing_employer_rejected():
    with pytest.raises(SourceResponseRejected):
        parse([{**LISTING, "companyName": ""}])


@pytest.mark.parametrize("url", [
    "http://jobicy.com/jobs/12345",
    "https://jobicy.com.example.invalid/jobs/12345",
    "https://jobicy.com@evil.invalid/jobs/12345",
    "https://jobicy.com:443/jobs/12345",
    "https://jobicy.com/redirect/12345",
    "https://jobicy.com/jobs/12345#fragment",
])
def test_marketplace_unsafe_links(url):
    assert safe_link(url, "jobicy") == ""


@pytest.mark.parametrize("provider,endpoint", [
    ("jobicy", "https://jobicy.com/api/jobs?count=100"),
    ("remoteok", "https://remoteok.com/api"),
])
def test_marketplace_transport_enabled(provider, endpoint):
    from aegis.services.job_provider_registry import (
        provider_endpoint,
        enabled_transport_hosts,
    )

    definition = resolve_provider(provider)

    assert definition.enabled
    assert definition.transport_host in enabled_transport_hosts()
    assert definition.pagination == "partial_feed"

    source = JobSourceInput(
        provider=provider,
        board="remote",
        company=definition.label,
    )

    assert provider_endpoint(source) == endpoint

    with pytest.raises(ValueError):
        provider_endpoint(
            source.model_copy(update={"board": "arbitrary"})
        )

    with pytest.raises(ValueError):
        provider_endpoint(source, offset=100)


@pytest.mark.parametrize("provider", [
    "workable", "recruitee", "wwr",
])
def test_unverified_provider_remains_disabled(provider):
    with pytest.raises(ValueError):
        resolve_provider(provider)


def test_marketplace_identity(
    authenticated_environment,
):
    _, _, _, path, _ = authenticated_environment

    for changed in (
        {"board": "another-board"},
        {"company": "Misleading company"},
    ):
        with pytest.raises(ValueError):
            discovery.create_source(
                1,
                SOURCE.model_copy(update=changed),
                path,
            )


def test_provider_cooldown(
    authenticated_environment, monkeypatch,
):
    _, _, _, path, _ = authenticated_environment

    monkeypatch.setattr(
        provider_throttle.time,
        "time",
        lambda: 100000,
    )

    provider_throttle.reserve_provider_request(
        "jobicy", path,
    )

    with pytest.raises(
        provider_throttle.ProviderCooldown
    ):
        provider_throttle.reserve_provider_request(
            "jobicy", path,
        )

    monkeypatch.setattr(
        provider_throttle.time,
        "time",
        lambda: 103600,
    )

    provider_throttle.reserve_provider_request(
        "jobicy", path,
    )

    monkeypatch.setattr(
        provider_throttle.time,
        "time",
        lambda: 100000,
    )

    with pytest.raises(
        provider_throttle.ProviderCooldown
    ):
        provider_throttle.reserve_provider_request(
            "jobicy", path,
        )


def test_marketplace_requires_owner_grant(
    authenticated_environment, monkeypatch,
):
    _, _, _, path, _ = authenticated_environment

    source = discovery.create_source(
        1, SOURCE, path,
    )

    def unexpected(*args, **kwargs):
        pytest.fail("Unauthorized network request")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", unexpected,
    )

    with pytest.raises(job_refresh.DiscoveryStopped):
        job_refresh.refresh_source(
            1, source["id"], path,
            force=True,
        )


def test_guest_cannot_use_owner_grant(
    authenticated_environment, monkeypatch,
):
    _, _, _, path, _ = authenticated_environment

    source = discovery.create_source(
        1, SOURCE, path,
    )

    monkeypatch.setattr(
        job_refresh,
        "public_runtime",
        lambda: True,
    )

    def unexpected(*args, **kwargs):
        pytest.fail("Unauthorized network request")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", unexpected,
    )

    with pytest.raises(job_refresh.DiscoveryStopped):
        job_refresh.refresh_source(
            1, source["id"], path,
            force=True,
            owner_authorized=True,
        )


REMOTEOK_SOURCE = JobSourceInput(
    provider="remoteok",
    board="remote",
    company="Remote OK",
)

WWR_SOURCE = JobSourceInput(
    provider="wwr",
    board="remote",
    company="We Work Remotely",
)

SMARTRECRUITERS_SOURCE = JobSourceInput(
    provider="smartrecruiters",
    board="synthetic",
    company="Synthetic Company",
)

REMOTEOK_LISTING = {
    "id": "12345",
    "position": "Backend Engineer",
    "company": "Synthetic Startup",
    "location": "United States",
    "tags": ["Python", "Engineering"],
    "description": "<p>Build reliable services</p>",
    "epoch": 1700000000,
    "url": (
        "https://remoteok.com/remote-jobs/"
        "remote-engineer-synthetic-12345"
    ),
    "apply_url": "https://untrusted.invalid/apply",
}

WWR_FEED = b"""
<rss version="2.0">
    <channel>
        <title>We Work Remotely</title>
        <item>
            <title>Synthetic Startup: Backend Engineer</title>
            <region>North America</region>
            <country>United States</country>
            <category>Programming</category>
            <type>Full-Time</type>
            <description><![CDATA[
                <p>Build reliable services</p>
                <script>unsafe()</script>
            ]]></description>
            <pubDate>Mon, 02 Nov 2026 12:00:00 GMT</pubDate>
            <link>https://weworkremotely.com/remote-jobs/synthetic-engineer</link>
        </item>
    </channel>
</rss>
"""

SMARTRECRUITERS_LISTING = {
    "id": "synthetic-id",
    "name": "Software Engineer",
    "location": {
        "city": "San Francisco",
        "country": "US",
        "hybrid": True,
        "remote": True,
    },
    "department": {"label": "Engineering"},
    "typeOfEmployment": {"label": "Full-time"},
}


def parse_remoteok(rows):
    return normalize_response(
        REMOTEOK_SOURCE,
        json.dumps([
            {"legal": "Source attribution required"},
            *rows,
        ]).encode(),
    )


def test_remoteok_normalization():
    job = parse_remoteok([REMOTEOK_LISTING])[0]

    assert job.external_id == "12345"
    assert job.employer_name == "Synthetic Startup"
    assert job.location == "United States"
    assert job.work_mode == "remote"
    assert job.published_at == 1700000000
    assert job.description == "Build reliable services"
    assert not job.apply_url


def test_remoteok_duplicate_rejected():
    with pytest.raises(SourceResponseRejected):
        parse_remoteok([
            REMOTEOK_LISTING,
            REMOTEOK_LISTING,
        ])


def test_remoteok_missing_legal_metadata():
    with pytest.raises(SourceResponseRejected):
        normalize_response(
            REMOTEOK_SOURCE,
            json.dumps([REMOTEOK_LISTING]).encode(),
        )


def test_remoteok_identifier_mismatch():
    with pytest.raises(SourceResponseRejected):
        parse_remoteok([
            {**REMOTEOK_LISTING, "id": "99999"},
        ])


def test_wwr_normalization():
    jobs = normalize_response(WWR_SOURCE, WWR_FEED)

    assert len(jobs) == 1

    job = jobs[0]

    assert job.employer_name == "Synthetic Startup"
    assert job.title == "Backend Engineer"
    assert "United States" in job.location
    assert job.work_mode == "remote"
    assert job.employment_type == "Full-Time"
    assert job.published_at is not None
    assert "Build reliable services" in job.description
    assert "unsafe()" not in job.description


def test_wwr_stable_identifier():
    first = normalize_response(
        WWR_SOURCE, WWR_FEED,
    )[0]

    second = normalize_response(
        WWR_SOURCE, WWR_FEED.replace(
            b"Backend Engineer",
            b"Senior Backend Engineer",
        ),
    )[0]

    assert first.external_id == second.external_id


@pytest.mark.parametrize("raw", [
    b"<rss>",
    b"<html></html>",
    b"<rss><channel/><channel/></rss>",
    b"<!DOCTYPE rss><rss><channel/></rss>",
    b"""<!DOCTYPE rss [
        <!ENTITY test SYSTEM "file:///nonexistent">
    ]><rss><channel>&test;</channel></rss>""",
])
def test_invalid_rss_rejected(raw):
    with pytest.raises(SourceResponseRejected):
        normalize_response(WWR_SOURCE, raw)


def test_wwr_ambiguous_employer_rejected():
    raw = WWR_FEED.replace(
        b"Synthetic Startup: Backend Engineer",
        b"Backend Engineer",
    )

    with pytest.raises(SourceResponseRejected):
        normalize_response(WWR_SOURCE, raw)


def test_wwr_duplicate_rejected():
    item = (
        WWR_FEED.split(b"<item>", 1)[1]
        .split(b"</item>", 1)[0]
    )

    raw = WWR_FEED.replace(
        b"</channel>",
        b"<item>" + item + b"</item></channel>",
    )

    with pytest.raises(SourceResponseRejected):
        normalize_response(WWR_SOURCE, raw)


@pytest.mark.parametrize("provider", [
    "remoteok", "wwr",
])
@pytest.mark.parametrize("suffix", [
    "/redirect/test",
    "/remote-jobs/test?redirect=unsafe",
    "/remote-jobs/test#fragment",
    "//remote-jobs/test",
])
def test_remote_marketplace_link_scope(
    provider, suffix,
):
    host = {
        "remoteok": "remoteok.com",
        "wwr": "weworkremotely.com",
    }[provider]

    assert safe_link(
        "https://" + host + suffix,
        provider,
    ) == ""


def test_smartrecruiters_normalization():
    job = normalize_response(
        SMARTRECRUITERS_SOURCE,
        json.dumps({
            "offset": 0,
            "totalFound": 1,
            "content": [SMARTRECRUITERS_LISTING],
        }).encode(),
    )[0]

    assert job.external_id == "synthetic-id"
    assert job.title == "Software Engineer"
    assert job.work_mode == "hybrid"
    assert job.department == "Engineering"
    assert not job.description


@pytest.mark.parametrize("changes", [
    {"offset": False},
    {"offset": 1},
    {"totalFound": 2},
    {"totalFound": -1},
])
def test_smartrecruiters_incomplete_snapshot(changes):
    payload = {
        "offset": 0,
        "totalFound": 1,
        "content": [SMARTRECRUITERS_LISTING],
        **changes,
    }

    with pytest.raises(SourceResponseRejected):
        normalize_response(
            SMARTRECRUITERS_SOURCE,
            json.dumps(payload).encode(),
        )


@pytest.mark.parametrize("source,listing", [
    (SOURCE, LISTING),
    (REMOTEOK_SOURCE, REMOTEOK_LISTING),
    (WWR_SOURCE, None),
])
def test_marketplace_missing_listing_retained(
    authenticated_environment,
    monkeypatch,
    source,
    listing,
):
    _, _, _, path, _ = authenticated_environment

    if source.provider == "jobicy":
        job = parse([listing])[0]
    elif source.provider == "remoteok":
        job = parse_remoteok([listing])[0]
    else:
        job = normalize_response(
            WWR_SOURCE, WWR_FEED,
        )[0]

    record = discovery.create_source(
        1, source, path,
    )

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 200000,
    )

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        [job],
        path,
    )

    before = discovery.list_jobs(1, path)["jobs"]

    assert len(before) == 1
    assert before[0]["company"] == "Synthetic Startup"
    assert before[0]["source_company"] == source.company
    assert before[0]["stale"] is False

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 203600,
    )

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        [],
        path,
    )

    after = discovery.list_jobs(1, path)["jobs"]

    assert len(after) == 1
    assert after[0]["id"] == before[0]["id"]
    assert after[0]["stale"] is True

    assert discovery.list_jobs(
        1, path, freshness="fresh",
    )["jobs"] == []

    assert len(discovery.list_jobs(
        1, path, freshness="stale",
    )["jobs"]) == 1


@pytest.mark.parametrize("source", [
    SOURCE,
    REMOTEOK_SOURCE,
])
def test_owner_marketplace_api_creation(
    authenticated_environment, source, monkeypatch,
):
    client, _, _, _, _ = authenticated_environment

    def unexpected(*args, **kwargs):
        pytest.fail("Source creation must not fetch external data")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", unexpected,
    )

    response = client.post(
        "/api/v1/career/sources",
        json=source.model_dump(mode="json"),
    )

    assert response.status_code == 200

    result = response.json()

    assert result["provider"] == source.provider
    assert result["board"] == "remote"
    assert result["company"] == source.company
    assert result["last_success_at"] is None


@pytest.mark.parametrize("provider", [
    "jobicy", "remoteok", "wwr",
])
@pytest.mark.parametrize("runtime", [
    "public", "demo",
])
def test_guest_marketplace_configuration_denied(
    monkeypatch, provider, runtime,
):
    from fastapi import HTTPException
    from aegis.api import discovery as api

    monkeypatch.setattr(
        api,
        "public_runtime",
        lambda: runtime == "public",
    )

    monkeypatch.setenv(
        "AEGIS_PUBLIC_DEMO",
        "1" if runtime == "demo" else "0",
    )

    with pytest.raises(HTTPException) as error:
        api.require_configurable_provider(provider)

    assert error.value.status_code == 403


@pytest.mark.parametrize("source", [
    SOURCE,
    REMOTEOK_SOURCE,
    WWR_SOURCE,
])
def test_marketplace_not_company_board(
    authenticated_environment, source,
):
    from aegis.services.company_intelligence import (
        get_company_intelligence,
    )

    _, _, _, path, _ = authenticated_environment

    record = discovery.create_source(
        1, source, path,
    )

    with pytest.raises(discovery.SourceNotFound):
        get_company_intelligence(
            1, record["id"], path,
        )


def test_authenticated_source_catalog(
    authenticated_environment,
):
    client, _, _, _, _ = authenticated_environment

    response = client.get("/api/v1/career/sources")

    assert response.status_code == 200

    result = response.json()

    assert isinstance(result["sources"], list)
    assert len(result["catalog"]) == 53
    assert result["marketplace_access"] is True

    assert {
        "greenhouse", "lever", "ashby", "smartrecruiters",
        "jobicy", "remoteok",
    } == set(result["available_providers"])

    names = {
        entry["name"] for entry in result["catalog"]
    }

    assert {
        "Jobicy",
        "Remote OK",
        "We Work Remotely",
        "YC Work at a Startup",
        "Wellfound",
    }.issubset(names)

    for entry in result["catalog"]:
        assert entry["website"].startswith("https://")


def test_partial_feed_retention_limit(
    authenticated_environment, monkeypatch,
):
    from aegis.schemas.discovery import (
        MAX_LISTINGS_PER_SOURCE,
    )

    _, _, _, path, _ = authenticated_environment

    record = discovery.create_source(
        1, SOURCE, path,
    )

    template = parse([LISTING])[0]

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 1000000,
    )

    original = [
        template.model_copy(update={
            "external_id": str(index),
            "posting_url":
                f"https://jobicy.com/jobs/{index}-synthetic",
        })
        for index in range(
            1, MAX_LISTINGS_PER_SOURCE + 1
        )
    ]

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        original,
        path,
    )

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 1003600,
    )

    new_job = template.model_copy(update={
        "external_id": "999999",
        "posting_url":
            "https://jobicy.com/jobs/999999-synthetic",
    })

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        [new_job],
        path,
    )

    from aegis.storage.database import connect

    with connect(path) as c:
        count = c.execute("""
            SELECT COUNT(*) FROM job_listings
            WHERE user_id = 1 AND source_id = ?
        """, (record["id"],)).fetchone()[0]

        current = c.execute("""
            SELECT COUNT(*) FROM job_listings
            WHERE user_id = 1 AND source_id = ?
                AND external_id = '999999'
        """, (record["id"],)).fetchone()[0]

    assert count == MAX_LISTINGS_PER_SOURCE
    assert current == 1


def test_marketplace_expired_cache_retention(
    authenticated_environment, monkeypatch,
):
    from aegis.schemas.discovery import CACHE_RETENTION

    _, _, _, path, _ = authenticated_environment

    record = discovery.create_source(
        1, SOURCE, path,
    )

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 1000000,
    )

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        parse([LISTING]),
        path,
    )

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 1000000 + CACHE_RETENTION + 1,
    )

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        [],
        path,
    )

    assert discovery.list_jobs(1, path)["jobs"] == []


def test_marketplace_cached_refresh_requires_grant(
    authenticated_environment, monkeypatch,
):
    _, _, _, path, _ = authenticated_environment

    record = discovery.create_source(
        1, SOURCE, path,
    )

    monkeypatch.setattr(
        discovery.time, "time",
        lambda: 1000000,
    )

    discovery.cache_snapshot(
        1,
        record["id"],
        record["revision"],
        parse([LISTING]),
        path,
    )

    with pytest.raises(job_refresh.DiscoveryStopped):
        job_refresh.refresh_source(
            1,
            record["id"],
            path,
            force=False,
            owner_authorized=False,
        )


def test_guest_marketplace_catalog_permissions(
    authenticated_environment, monkeypatch,
):
    from aegis.api import discovery as api

    client, _, _, _, _ = authenticated_environment

    monkeypatch.setattr(
        api, "public_runtime", lambda: True,
    )

    response = client.get("/api/v1/career/sources")

    assert response.status_code == 200

    result = response.json()

    assert result["marketplace_access"] is False
    assert set(result["available_providers"]) == {
        "greenhouse", "lever", "ashby", "smartrecruiters",
    }

    for source in (SOURCE, REMOTEOK_SOURCE, WWR_SOURCE):
        response = client.post(
            "/api/v1/career/sources",
            json=source.model_dump(mode="json"),
        )

        assert response.status_code == 403


def test_owner_wwr_creation_denied(
    authenticated_environment, monkeypatch,
):
    client, _, _, _, _ = authenticated_environment

    def unexpected(*args, **kwargs):
        pytest.fail("Disabled provider must not access network")

    monkeypatch.setattr(
        job_refresh, "fetch_jobs", unexpected,
    )

    response = client.post(
        "/api/v1/career/sources",
        json=WWR_SOURCE.model_dump(mode="json"),
    )

    assert response.status_code == 422

    directory = client.get("/api/v1/career/sources")

    assert directory.status_code == 200

    result = directory.json()

    assert "wwr" not in result["available_providers"]

    entry = next(
        entry for entry in result["catalog"]
        if entry["name"] == "We Work Remotely"
    )

    assert entry["access"] == "manual"


def test_wwr_transport_host_excluded():
    from aegis.services.job_provider_registry import (
        enabled_transport_hosts,
        provider_endpoint,
    )

    assert (
        "weworkremotely.com"
        not in enabled_transport_hosts()
    )

    with pytest.raises(ValueError):
        provider_endpoint(WWR_SOURCE)
