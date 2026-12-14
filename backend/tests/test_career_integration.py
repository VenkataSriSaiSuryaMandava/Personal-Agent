"""Career integration with the reviewed processing boundary."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from aegis.schemas.career import CareerProfile
from aegis.schemas.discovery import JobListing

from aegis.services import career_intelligence
from aegis.services.job_matching import match_job

from aegis.distributed import career_mcp_host
from aegis.distributed import career_host, career_protocol



def install_exchange(monkeypatch, callback):
    def invoke(skill, arguments):
        assert skill == "career-assessment"

        payload = {
            "operation": "match",
            "version": 1,
            **arguments,
        }

        try:
            actual = callback(payload)
            expected = career_protocol.process(payload)

            if career_protocol.encode(actual) != career_protocol.encode(expected):
                raise ValueError("Career response mismatch")

            return expected

        except (OSError, ValueError):
            raise career_host.CareerUnavailable(
                "Career MCP unavailable"
            ) from None

    monkeypatch.setattr(
        career_mcp_host, "invoke", invoke,
    )


@pytest.fixture
def scenario(monkeypatch):
    profile = {
        "revision": 3,
        "profile": CareerProfile(
            skills=["Python"],
            target_roles=["Software Engineer"],
        ).model_dump(),
    }

    listing = JobListing(
        external_id="synthetic-job",
        title="Software Engineer",
        description="Required skills: Python.",
        posting_url="https://example.invalid/job",
    )

    job = {
        **listing.model_dump(),
        "provider": "manual",
        "last_seen_at": 100,
        "stale": False,
    }

    resume = {
        "id": "synthetic-resume",
        "title": "Synthetic resume",
        "revision": 2,
        "extracted_text": "Python development experience.",
    }

    class Row(dict):
        def __iter__(self):
            return iter(self.values())

    state = {
        "profile": profile,
        "job": job,
        "resume": Row(resume),
    }

    def get_job(*args):
        return state["job"].copy()

    def get_profile(*args):
        return state["profile"].copy()

    @contextmanager
    def connect(*args):
        yield SimpleNamespace(
            execute=lambda *args: SimpleNamespace(
                fetchone=lambda: (
                    Row(state["resume"])
                    if state["resume"] is not None
                    else None
                ),
            ),
        )

    monkeypatch.setattr(
        career_intelligence.discovery,
        "get_job",
        get_job,
    )

    monkeypatch.setattr(
        career_intelligence.career,
        "get_profile",
        get_profile,
    )

    monkeypatch.setattr(
        career_intelligence,
        "connect",
        connect,
    )

    monkeypatch.setattr(
        career_intelligence,
        "listing_indicators",
        lambda job: {},
    )

    monkeypatch.setenv("AEGIS_CAREER_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    return state, listing


IDENTIFIER = "00000000-0000-4000-8000-000000000001"


def test_both_assessment_paths_use_worker(
    scenario, monkeypatch, tmp_path,
):
    state, listing = scenario
    requests = []

    def exchange(payload):
        requests.append(payload)
        return career_protocol.process(payload)

    install_exchange(monkeypatch, exchange)

    result = career_intelligence.analyze_job(
        1, IDENTIFIER, tmp_path / "synthetic.db",
    )

    assert len(requests) == 2

    assert requests[0]["resume_only"] is False
    assert requests[1]["resume_only"] is True
    assert requests[1]["profile"]["skills"] == []

    expected = match_job(
        CareerProfile.model_validate(
            state["profile"]["profile"]
        ),
        listing,
        state["resume"]["extracted_text"],
    ).model_dump()

    matching = result["matching"]

    for name, value in expected.items():
        if name != "provenance":
            assert matching[name] == value

    assert matching["provenance"]["profile_revision"] == 3
    assert matching["provenance"]["resume_revision"] == 2

    assert result["resume_alignment"]["score"] is None


def test_ats_estimate_weights_required_resume_mentions(scenario, monkeypatch, tmp_path):
    state, _ = scenario
    state["job"]["description"] = (
        "Required skills: Python and Java.\nPreferred skills: SQL."
    )
    state["resume"]["extracted_text"] = "Built Python services and wrote SQL queries."
    install_exchange(monkeypatch, career_protocol.process)

    result = career_intelligence.analyze_job(1, IDENTIFIER, tmp_path / "synthetic.db")

    assert result["resume_alignment"]["score"] == 60


def test_worker_failure_rejected(
    scenario, monkeypatch, tmp_path,
):
    def unavailable(payload):
        raise OSError("Synthetic outage")

    install_exchange(monkeypatch, unavailable)

    with pytest.raises(career_host.CareerUnavailable):
        career_intelligence.analyze_job(
            1, IDENTIFIER, tmp_path / "synthetic.db",
        )


@pytest.mark.parametrize("changed", [
    "profile",
    "job",
    "resume",
    "resume_removed",
])
def test_changed_assessment_rejected(
    scenario, monkeypatch, tmp_path, changed,
):
    state, _ = scenario

    def exchange(payload):
        result = career_protocol.process(payload)

        if changed == "profile":
            state["profile"]["revision"] += 1

        elif changed == "job":
            state["job"]["title"] = "Changed job"

        elif changed == "resume":
            state["resume"]["revision"] += 1

        elif changed == "resume_removed":
            state["resume"] = None

        return result

    install_exchange(monkeypatch, exchange)

    with pytest.raises(career_host.CareerUnavailable):
        career_intelligence.analyze_job(
            1, IDENTIFIER, tmp_path / "synthetic.db",
        )


def test_local_compatibility_mode(
    scenario, monkeypatch, tmp_path,
):
    monkeypatch.setenv("AEGIS_CAREER_SERVICE", "0")

    def forbidden(payload):
        raise AssertionError("Unexpected worker access")

    monkeypatch.setattr(
        career_mcp_host, "invoke", forbidden,
    )

    result = career_intelligence.analyze_job(
        1, IDENTIFIER, tmp_path / "synthetic.db",
    )

    assert result["matching"]["provenance"] is not None
