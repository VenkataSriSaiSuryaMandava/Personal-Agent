import pytest

from aegis.services import grounded_job_ingestion as ingestion
from aegis.services import grounded_discovery_pipeline as pipeline


URL = "https://jobs.lever.co/synthetic/12345678-1234-1234-1234-123456789012"


def grounded(urls):
    return {
        "status": "grounded_candidates",
        "references": [
            {"url": url, "title": "Synthetic result"}
            for url in urls
        ],
        "reported_search_queries": 1,
        "verified_jobs": 0,
        "availability_verified": False,
        "billing_verified": False,
    }


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(
        ingestion, "private_owner",
        lambda user_id: user_id == 1,
    )

    monkeypatch.setattr(
        ingestion,
        "require_discovery_enabled",
        lambda path: None,
    )

    monkeypatch.setattr(
        ingestion.discovery,
        "list_sources",
        lambda *args: [],
    )


def test_import_grounded_job(owner, monkeypatch, tmp_path):
    calls = []

    def retrieve(user_id, url, path, **kwargs):
        calls.append(url)

        kwargs["check_session"]()

        return {
            "result": "imported",
            "job": {
                "id": "synthetic-job",
                "posting_url": URL,
                "title": "Synthetic Engineer",
            },
        }

    monkeypatch.setattr(
        ingestion, "retrieve_import_job", retrieve,
    )

    result = ingestion.ingest_grounded_results(
        1,
        grounded([URL]),
        tmp_path / "synthetic.db",
        check_session=lambda: None,
        approved=True,
    )

    assert calls == [URL]
    assert result["imported_count"] == 1
    assert result["unique_job_count"] == 1
    assert result["new_source_count"] == 1
    assert result["availability_guaranteed"] is False


def test_duplicate_job_not_returned_twice(
    owner, monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        ingestion,
        "retrieve_import_job",
        lambda *args, **kwargs: {
            "result": "existing",
            "job": {
                "id": "same-job",
                "posting_url": URL,
            },
        },
    )

    result = ingestion.ingest_grounded_results(
        1,
        grounded([
            URL,
            URL + "?source=synthetic",
        ]),
        tmp_path / "synthetic.db",
        check_session=lambda: None,
        approved=True,
    )

    assert result["cached_count"] == 2
    assert result["unique_job_count"] == 1


def test_restricted_page_does_not_stop_other_imports(
    owner, monkeypatch, tmp_path,
):
    calls = []

    def retrieve(user_id, url, path, **kwargs):
        calls.append(url)

        if len(calls) == 1:
            return {
                "result": "manual_required",
                "reason": "access_restricted",
                "job": None,
            }

        return {
            "result": "imported",
            "job": {
                "id": "synthetic-job",
                "posting_url": URL,
            },
        }

    monkeypatch.setattr(
        ingestion, "retrieve_import_job", retrieve,
    )

    result = ingestion.ingest_grounded_results(
        1,
        grounded([
            "https://example.invalid/restricted",
            URL,
        ]),
        tmp_path / "synthetic.db",
        check_session=lambda: None,
        approved=True,
    )

    assert result["attempted_count"] == 2
    assert result["imported_count"] == 1

    assert result["outcomes"][
        "manual_required:access_restricted"
    ] == 1


def test_import_budget(owner, monkeypatch, tmp_path):
    monkeypatch.setattr(
        ingestion,
        "retrieve_import_job",
        lambda *args, **kwargs: {
            "result": "manual_required",
            "reason": "extraction_failed",
        },
    )

    result = ingestion.ingest_grounded_results(
        1,
        grounded([
            f"https://example.invalid/jobs/{i}"
            for i in range(10)
        ]),
        tmp_path / "synthetic.db",
        check_session=lambda: None,
        approved=True,
        limit=3,
    )

    assert result["attempted_count"] == 3
    assert result["remaining_count"] == 7


@pytest.mark.parametrize("user_id,approved", [
    (2, True),
    (1, False),
    (1, None),
])
def test_permission_required(
    owner, tmp_path, user_id, approved,
):
    with pytest.raises(PermissionError):
        ingestion.ingest_grounded_results(
            user_id,
            grounded([URL]),
            tmp_path / "synthetic.db",
            check_session=lambda: None,
            approved=approved,
        )


def test_revocation_stops_further_retrieval(
    owner, monkeypatch, tmp_path,
):
    calls = []
    revoked = False

    def check():
        if revoked:
            raise PermissionError("Session revoked")

    def retrieve(*args, **kwargs):
        nonlocal revoked

        calls.append(True)
        revoked = True

        return {
            "result": "manual_required",
            "reason": "extraction_failed",
        }

    monkeypatch.setattr(
        ingestion, "retrieve_import_job", retrieve,
    )

    with pytest.raises(PermissionError):
        ingestion.ingest_grounded_results(
            1,
            grounded([
                URL,
                "https://example.invalid/job",
            ]),
            tmp_path / "synthetic.db",
            check_session=check,
            approved=True,
        )

    assert len(calls) == 1


def test_pipeline_connects_search_and_import(
    monkeypatch, tmp_path,
):
    calls = []

    monkeypatch.setattr(
        pipeline,
        "execute_search",
        lambda *args, **kwargs: {
            **grounded([URL]),
            "model": "gemini-3.1-flash-lite",
            "usage": {"total_tokens": 50},
            "provider_requests": 1,
        },
    )

    def ingest(user_id, result, path, **kwargs):
        calls.append(result)

        assert kwargs["approved"] is True
        assert kwargs["limit"] == 3

        return {
            "status": "complete",
            "unique_job_count": 1,
        }

    monkeypatch.setattr(
        pipeline,
        "ingest_grounded_results",
        ingest,
    )

    result = pipeline.discover_jobs(
        1,
        "Synthetic reviewed query",
        tmp_path / "synthetic.db",
        approved=True,
        check_session=lambda: None,
        import_limit=3,
    )

    assert len(calls) == 1
    assert result["unique_job_count"] == 1
    assert result["provider_requests"] == 1
    assert result["usage"]["total_tokens"] == 50
    assert result["private_resume_transmitted"] is False


def test_invalid_budget_before_search(
    monkeypatch, tmp_path,
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected search")

    monkeypatch.setattr(
        pipeline, "execute_search", forbidden,
    )

    with pytest.raises(ValueError):
        pipeline.discover_jobs(
            1,
            "Synthetic query",
            tmp_path / "synthetic.db",
            approved=True,
            check_session=lambda: None,
            import_limit=100,
        )
