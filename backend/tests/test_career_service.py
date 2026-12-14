import tempfile
import threading

from pathlib import Path

import pytest

from aegis.schemas.career import CareerProfile
from aegis.schemas.discovery import JobListing
from aegis.services.job_matching import match_job

from aegis.distributed import career_mcp_host
from aegis.distributed import career_host
from aegis.distributed import career_engine
from aegis.distributed import career_protocol

from aegis.distributed.career_server import Server, Session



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
def inputs():
    profile = CareerProfile(
        full_name="Synthetic Candidate",
        email="synthetic@example.invalid",
        phone="0000000000",
        summary="Unrelated private summary",
        skills=["Python", "SQL"],
        target_roles=["Software Engineer"],
        target_locations=["California"],
        work_mode="remote",
        employment_type="full_time",
    )

    job = JobListing(
        external_id="synthetic-listing",
        title="Software Engineer",
        location="California",
        employer_name="Synthetic employer",
        description="Required skills: Python and SQL.",
        posting_url="https://example.invalid/job",
        employment_type="Full-time",
        work_mode="remote",
    )

    return profile, job


@pytest.mark.parametrize("resume_only", [True, False])
def test_matching_parity(inputs, resume_only):
    profile, job = inputs
    resume = "Python and SQL development experience."

    payload = career_engine.project(
        profile, job, resume,
        resume_only=resume_only,
    )

    actual = career_engine.assess(payload)

    expected = match_job(
        profile, job, resume,
        resume_only=resume_only,
    ).model_dump(mode="json")

    assert actual["result"] == expected


def test_private_fields_excluded(inputs):
    payload = career_engine.project(*inputs)

    assert set(payload["profile"]) == set(
        career_engine.PROFILE_FIELDS
    )

    assert set(payload["job"]) == set(
        career_engine.JOB_FIELDS
    )

    encoded = career_protocol.encode(payload)

    for forbidden in (
        b"Synthetic Candidate",
        b"synthetic@example.invalid",
        b"0000000000",
        b"Unrelated private summary",
        b"synthetic-listing",
        b"Synthetic employer",
    ):
        assert forbidden not in encoded


def test_resume_only_excludes_profile_skills(inputs):
    payload = career_engine.project(
        *inputs, resume_only=True,
    )

    assert payload["profile"]["skills"] == []


@pytest.mark.parametrize("key,value", [
    ("version", True),
    ("version", 2),
    ("resume_only", 1),
    ("resume_text", "x" * 100001),
    ("operation", "submit_application"),
    ("unexpected", "not allowed"),
])
def test_invalid_contract(inputs, key, value):
    payload = career_engine.project(*inputs)
    payload[key] = value

    with pytest.raises(ValueError):
        career_engine.assess(payload)


def test_unrelated_profile_fields_rejected(inputs):
    payload = career_engine.project(*inputs)
    payload["profile"]["email"] = "synthetic@example.invalid"

    with pytest.raises(ValueError):
        career_engine.assess(payload)


def test_unauthorized_operation():
    with pytest.raises(ValueError):
        career_protocol.process({"operation": "apply"})


def test_no_execution_authority():
    result = career_protocol.process({
        "operation": "describe",
    })

    assert result["external_execution_authorized"] is False
    assert result["persistence_authority"] == "owner_backend"


@pytest.mark.parametrize("runtime", ["public", "invalid"])
def test_distributed_mode_rejects_nonowner(monkeypatch, runtime):
    monkeypatch.setenv("AEGIS_CAREER_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", runtime)

    with pytest.raises(career_host.CareerUnavailable):
        career_host.distributed_enabled()


def enable_private(monkeypatch):
    monkeypatch.setenv("AEGIS_CAREER_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")


def test_exact_response(inputs, monkeypatch):
    enable_private(monkeypatch)

    install_exchange(
        monkeypatch, career_protocol.process,
    )

    assert career_host.match_career(*inputs) == match_job(*inputs)


def test_tampered_response_rejected(inputs, monkeypatch):
    enable_private(monkeypatch)

    def tamper(payload):
        result = career_protocol.process(payload)
        score = result["result"]["score"]
        result["result"]["score"] = 1 if score == 0 else 0
        return result

    install_exchange(monkeypatch, tamper)

    with pytest.raises(career_host.CareerUnavailable):
        career_host.match_career(*inputs)


def test_unavailable_worker_no_fallback(inputs, monkeypatch):
    enable_private(monkeypatch)

    def unavailable(payload):
        raise OSError("Synthetic service outage")

    install_exchange(monkeypatch, unavailable)

    with pytest.raises(career_host.CareerUnavailable):
        career_host.match_career(*inputs)


def test_real_socket_transport(inputs, monkeypatch):
    with tempfile.TemporaryDirectory(
        prefix="aegis-career-",
        dir="/tmp",
    ) as directory:
        address = str(Path(directory) / "c.sock")

        # Peer credentials are verified separately on Linux.
        monkeypatch.setattr(
            "aegis.distributed.career_server.check_peer",
            lambda connection: None,
        )
        monkeypatch.setattr(
            career_host,
            "check_peer",
            lambda connection: None,
        )

        with Server(address, Session) as server:
            worker = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )

            worker.start()

            try:
                payload = career_engine.project(*inputs)

                actual = career_host.exchange(
                    payload, address,
                )

                assert actual == career_protocol.process(payload)

            finally:
                server.shutdown()
                worker.join(timeout=3)
