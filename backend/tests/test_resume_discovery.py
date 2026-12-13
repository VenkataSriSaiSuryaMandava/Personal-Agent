import pytest

from fastapi.testclient import TestClient

from aegis.main import app
from aegis.schemas.career import CareerProfile, ResumeMetadata
from aegis.schemas.discovery import JobListing
from aegis.services import job_refresh, resume_discovery
from aegis.storage import career


ENDPOINT = "/api/v1/career/resume-discovery"


def add_resume(path, text, title="Master"):
    return career.create_resume(
        1, ResumeMetadata(title=title, media_type="text/plain"),
        text.encode(), path,
    )


def test_discovers_ranks_and_deduplicates(
    authenticated_environment, monkeypatch,
):
    client, _, _, path, _ = authenticated_environment
    add_resume(path, "Data Analyst\nPython and SQL\n"
               "4 years of professional experience\nPRIVATE RESUME LINE")
    add_resume(path, "Rust\nSoftware Engineer", title="Inactive")
    career.save_profile(
        1, CareerProfile(skills=["Rust"], sponsorship_required="yes",
                         work_mode="remote"), 0, path,
    )
    for board in ("synthetic", "another"):
        assert client.post("/api/v1/career/sources", json={
            "provider": "greenhouse", "board": board,
            "company": board, "enabled": True,
        }).status_code == 200

    def listing(identifier, *, description="Required skills:\nPython and SQL", **fields):
        values = {
            "title": "Senior Data Analyst",
            "location": "New York, NY",
            "work_mode": "remote",
            "posting_url": f"https://boards.greenhouse.io/synthetic/jobs/{identifier}",
            **fields,
        }
        return JobListing(external_id=identifier, description=description, **values)

    boards = []

    def fetch(source):
        boards.append((source.provider, source.board))
        if source.board == "another":
            return [listing("123")]
        return [
            listing("123"),
            listing("234", description="Required skills:\nRust"),
            listing("345", description=""),
            listing("456", description="No visa sponsorship."),
            listing("567", location="London, United Kingdom"),
            listing("678", work_mode="onsite"),
            listing("789", title="Software Engineer"),
        ]

    monkeypatch.setattr(job_refresh, "fetch_jobs", fetch)
    response = client.post(ENDPOINT, json={})
    assert response.status_code == 200
    assert "PRIVATE RESUME LINE" not in response.text
    data = response.json()
    assert data["status"] == "complete"
    assert data["roles"] == ["data analyst"]
    assert data["skills"] == ["Python", "SQL"]
    assert data["stated_years"] == 4
    assert set(boards) == {("greenhouse", "synthetic"), ("greenhouse", "another")}
    assert data["refresh_outcomes"] == {"success": 2}
    assert data["evaluated"] == 3
    good, weak, meta = data["jobs"]
    assert good["posting_url"].endswith("/123")
    assert good["matching_source_count"] == 2
    assert weak["external_id"] == "234"
    assert good["resume_match"]["score"] > weak["resume_match"]["score"]
    assert meta["resume_match"]["score"] is None
    assert "description" not in good

    assert client.post("/api/v1/career/job", json={
        "id": good["id"],
    }).status_code == 200
    rerun = client.post(ENDPOINT, json={}).json()
    assert rerun["refresh_outcomes"] == {"cached": 2}
    assert len(boards) == 2
    assert [job["external_id"] for job in rerun["jobs"]] == ["234", "345"]


def test_guards_run_before_refresh(authenticated_environment, monkeypatch):
    client, _, _, path, _ = authenticated_environment

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected board fetch")

    monkeypatch.setattr(job_refresh, "fetch_jobs", unexpected)
    assert TestClient(app).post(ENDPOINT, json={}).status_code in {401, 403}
    assert client.post(ENDPOINT, json={"query": "private"}).status_code == 422
    assert client.post(ENDPOINT + "?query=private", json={}).status_code == 422
    assert client.post(ENDPOINT, json={}).json() == {"status": "resume_required"}
    add_resume(path, "Unreadable roles, though text was extracted")
    assert client.post(ENDPOINT, json={}).json() == {"status": "roles_required"}
    with monkeypatch.context() as context:
        context.setenv("AEGIS_PUBLIC_DEMO", "1")
        assert client.post(ENDPOINT, json={}).status_code == 403
    monkeypatch.setenv("AEGIS_EMERGENCY_STOP", "1")
    assert client.post(ENDPOINT, json={}).status_code == 403


def test_source_budget_and_evidence_change(authenticated_environment, monkeypatch):
    client, _, _, path, _ = authenticated_environment
    add_resume(path, "Data Analyst\nPython")
    for index in range(resume_discovery.MAX_BOARDS + 1):
        assert client.post("/api/v1/career/sources", json={
            "provider": "lever", "board": f"board-{index}",
            "company": f"Company {index}", "enabled": True,
        }).status_code == 200

    boards = []

    def fetch(source):
        if not boards:
            career.save_profile(
                1, CareerProfile(target_roles=["Data Scientist"]), 0, path,
            )
        boards.append(source.board)
        return []

    monkeypatch.setattr(job_refresh, "fetch_jobs", fetch)
    result = client.post(ENDPOINT, json={})
    assert result.json() == {"status": "evidence_changed"}
    assert len(boards) == resume_discovery.MAX_BOARDS
    result = client.post(ENDPOINT, json={}).json()
    assert result["status"] == "complete"
    assert result["configured_boards"] == resume_discovery.MAX_BOARDS + 1
    assert len(set(boards)) == resume_discovery.MAX_BOARDS + 1

def test_empty_configuration_uses_catalog(authenticated_environment, monkeypatch):
    client, _, _, path, _ = authenticated_environment
    add_resume(path, "Software Engineer\nPython")
    boards = []
    def fetch(source):
        boards.append((source.provider, source.board))
        return []
    monkeypatch.setattr(job_refresh, "fetch_jobs", fetch)
    data = client.post(ENDPOINT, json={}).json()
    assert data["status"] == "complete"
    assert data["automatically_added_boards"] == 3
    assert set(boards) == {("greenhouse", "stripe"), ("lever", "palantir"), ("ashby", "ashby")}
    assert client.post(ENDPOINT, json={}).json()["automatically_added_boards"] == 0


def test_disabled_sources_are_not_overridden(authenticated_environment, monkeypatch):
    client, _, _, path, _ = authenticated_environment
    add_resume(path, "Software Engineer\nPython")
    assert client.post("/api/v1/career/sources", json={
        "provider": "lever", "board": "synthetic", "company": "Synthetic", "enabled": False,
    }).status_code == 200
    def unexpected(*args, **kwargs):
        pytest.fail("Disabled configuration must not fetch")
    monkeypatch.setattr(job_refresh, "fetch_jobs", unexpected)
    data = client.post(ENDPOINT, json={}).json()
    assert data["status"] == "complete"
    assert data["automatically_added_boards"] == 0
    assert data["configured_boards"] == 0
