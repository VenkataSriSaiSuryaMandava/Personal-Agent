import tempfile
import threading
from pathlib import Path

import pytest

from aegis.distributed import research_engine
from aegis.distributed import research_host
from aegis.distributed import research_mcp
from aegis.distributed import research_mcp_host

from aegis.distributed.skills import reviewed_tool
from aegis.distributed.research_server import Server, Session


def arguments():
    return {
        "source": {
            "id": "00000000-0000-4000-8000-000000000001",
            "company": "Synthetic Company",
            "provider": "greenhouse",
            "board": "synthetic",
            "last_success_at": 1000,
            "last_attempt_at": 1000,
            "last_result": "success",
        },
        "count": 2,
        "modes": [
            {"work_mode": "remote", "count": 2},
        ],
        "departments": [
            {"department": "Engineering", "count": 2},
        ],
        "now": 1100,
    }


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setenv("AEGIS_RESEARCH_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    monkeypatch.setattr(
        "aegis.distributed.research_server.check_peer",
        lambda connection: None,
    )

    monkeypatch.setattr(
        research_host,
        "check_peer",
        lambda connection: None,
    )

    with tempfile.TemporaryDirectory(
        prefix="aegis-rmcp-", dir="/tmp",
    ) as directory:
        address = str(Path(directory) / "r.sock")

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
    assert reviewed_tool("research-catalog") == "research.catalog"
    assert reviewed_tool("company-research") == "research.company_summary"


def test_real_catalog(worker):
    result = research_mcp_host.invoke(
        "research-catalog", {}, worker,
    )

    assert result == research_engine.describe()
    assert result["independent_research"] is False


def test_real_summary(worker):
    selected = arguments()

    result = research_mcp_host.invoke(
        "company-research", selected, worker,
    )

    assert result["result"] == research_engine.summarize(
        **selected
    )

    assert result["external_execution_authorized"] is False


def test_application_transport(worker):
    result = research_host.exchange(
        {
            "operation": "company_summary",
            "version": 1,
            **arguments(),
        },
        worker,
    )

    assert result["result"]["open_listings"] == 2
    assert result["result"]["identity_verified"] is False


def test_legacy_health(worker):
    assert research_host.exchange(
        {"operation": "health"}, worker,
    ) == {"status": "ok", "version": 1}


def test_tampered_response(worker, monkeypatch):
    original = research_mcp.result_payload

    def tamper(data):
        response = original(data)

        response["structuredContent"] = {
            **data,
            "external_execution_authorized": True,
        }

        return response

    monkeypatch.setattr(
        research_mcp, "result_payload", tamper,
    )

    with pytest.raises(research_host.ResearchUnavailable):
        research_mcp_host.invoke(
            "company-research", arguments(), worker,
        )


@pytest.mark.parametrize("skill", [
    "browse-web",
    "contact-recruiter",
    "submit-application",
])
def test_unregistered_skill(worker, skill):
    with pytest.raises(research_host.ResearchUnavailable):
        research_mcp_host.invoke(skill, {}, worker)


def test_public_mode_denied(worker, monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "public")

    with pytest.raises(research_host.ResearchUnavailable):
        research_mcp_host.invoke(
            "research-catalog", {}, worker,
        )


def test_private_field_rejected(worker):
    selected = arguments()
    selected["source"]["email"] = "private@example.invalid"

    with pytest.raises(research_host.ResearchUnavailable):
        research_mcp_host.invoke(
            "company-research", selected, worker,
        )


def test_unavailable_worker(worker):
    with pytest.raises(research_host.ResearchUnavailable):
        research_mcp_host.invoke(
            "research-catalog", {}, worker + ".absent",
        )


def test_invalid_catalog_arguments(worker):
    with pytest.raises(research_host.ResearchUnavailable):
        research_mcp_host.invoke(
            "research-catalog", {"extra": True}, worker,
        )


def test_requires_initialization():
    response = research_mcp.Session().process({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "research.catalog",
            "arguments": {},
        },
    })

    assert "error" in response
