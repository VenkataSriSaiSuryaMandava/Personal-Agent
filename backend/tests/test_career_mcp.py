import tempfile
import threading

from pathlib import Path

import pytest

from aegis.schemas.career import CareerProfile
from aegis.schemas.discovery import JobListing

from aegis.distributed import career_engine
from aegis.distributed import career_host
from aegis.distributed import career_mcp
from aegis.distributed import career_mcp_host

from aegis.distributed.skills import reviewed_tool

from aegis.distributed.career_server import (
    Server,
    Session,
)


def arguments():
    payload = career_engine.project(
        CareerProfile(skills=["Python"]),
        JobListing(
            external_id="synthetic",
            title="Software Engineer",
            description="Required skills: Python.",
            posting_url="https://example.invalid/job",
        ),
        "Python development experience.",
    )

    return {
        key: value
        for key, value in payload.items()
        if key not in {"operation", "version"}
    }


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setenv("AEGIS_CAREER_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    monkeypatch.setattr(
        "aegis.distributed.career_server.check_peer",
        lambda connection: None,
    )

    monkeypatch.setattr(
        career_mcp_host, "check_peer",
        lambda connection: None,
    )

    with tempfile.TemporaryDirectory(
        prefix="aegis-cmcp-", dir="/tmp",
    ) as directory:
        address = str(Path(directory) / "c.sock")

        with Server(address, Session) as server:
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )

            thread.start()

            try:
                yield address

            finally:
                server.shutdown()
                thread.join(timeout=3)


def test_registered_skills():
    assert reviewed_tool("career-assessment") == "career.match"
    assert reviewed_tool("career-catalog") == "career.catalog"


def test_real_catalog(worker):
    actual = career_mcp_host.invoke(
        "career-catalog", {}, worker,
    )

    assert actual == career_engine.describe()
    assert actual["external_execution_authorized"] is False


def test_real_assessment(worker):
    selected = arguments()

    result = career_mcp_host.invoke(
        "career-assessment", selected, worker,
    )

    assert result == career_mcp.call_tool(
        "career.match", selected,
    )


def test_application_host_uses_real_mcp(worker, monkeypatch):
    invoke = career_mcp_host.invoke

    monkeypatch.setattr(
        career_mcp_host,
        "invoke",
        lambda skill, selected: invoke(
            skill, selected, worker,
        ),
    )

    result = career_host.match_career(
        CareerProfile(skills=["Python"]),
        JobListing(
            external_id="synthetic",
            title="Engineer",
            description="Required skills: Python.",
            posting_url="https://example.invalid/job",
        ),
    )

    assert result.algorithm_version == "1.0"


def test_large_assessment(worker):
    selected = arguments()
    selected["resume_text"] = "Python experience. " * 5000

    result = career_mcp_host.invoke(
        "career-assessment", selected, worker,
    )

    assert result["version"] == 1


def test_unregistered_skill(worker):
    with pytest.raises(career_host.CareerUnavailable):
        career_mcp_host.invoke(
            "submit-application", {}, worker,
        )


def test_catalog_rejects_arguments(worker):
    with pytest.raises(career_host.CareerUnavailable):
        career_mcp_host.invoke(
            "career-catalog", {"extra": True}, worker,
        )


def test_private_fields_rejected(worker):
    selected = arguments()
    selected["profile"]["email"] = "synthetic@example.invalid"

    with pytest.raises(career_host.CareerUnavailable):
        career_mcp_host.invoke(
            "career-assessment", selected, worker,
        )


def test_public_runtime_denied(worker, monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(career_host.CareerUnavailable):
        career_mcp_host.invoke(
            "career-catalog", {}, worker,
        )


def test_unavailable_worker(worker):
    with pytest.raises(career_host.CareerUnavailable):
        career_mcp_host.invoke(
            "career-catalog", {}, worker + ".absent",
        )


def test_tampered_response(worker, monkeypatch):
    original = career_mcp.result_payload

    def tamper(data):
        result = original(data)
        result["structuredContent"] = {
            **data,
            "external_execution_authorized": True,
        }
        return result

    monkeypatch.setattr(
        career_mcp, "result_payload", tamper,
    )

    with pytest.raises(career_host.CareerUnavailable):
        career_mcp_host.invoke(
            "career-assessment", arguments(), worker,
        )


def test_mcp_requires_initialization():
    session = career_mcp.Session()

    response = session.process({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "career.catalog",
            "arguments": {},
        },
    })

    assert "error" in response


def test_resume_discovery_roles_fit_real_worker_contract(worker):
    from aegis.schemas.career import MAX_TARGET_ROLES
    from aegis.services.resume_discovery import resume_search

    configured_roles = [f"custom role {index}" for index in range(MAX_TARGET_ROLES - 1)]
    profile = CareerProfile(target_roles=configured_roles)
    resume = "Software Engineer\nData Analyst\nPython"
    roles, _, _ = resume_search(profile, resume)
    assert roles == [*configured_roles, "software engineer"]

    selected = arguments()
    selected["profile"]["target_roles"] = roles
    selected["profile"]["skills"] = []
    selected["resume_only"] = True
    selected["resume_text"] = resume
    result = career_mcp_host.invoke("career-assessment", selected, worker)
    assert result["result"]["algorithm_version"] == "1.0"
