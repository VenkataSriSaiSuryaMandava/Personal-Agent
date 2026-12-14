import json

import pytest

from aegis.services import ai_job_extraction as extraction
from aegis.services import ai_job_extraction_service as service
from aegis.services import public_job_page
from aegis.distributed.inference_contract import validate_payload
from aegis.security.gateway import GatewayDenied
from aegis.storage.database import connect


URL = "https://example.com/jobs/synthetic"

LINES = [
    "Software Engineer",
    "Synthetic Technology",
    "United States",
    (
        "Responsibilities include developing software "
        "and maintaining reliable production systems."
    ),
    (
        "Required qualifications include Python "
        "and software development experience."
    ),
]


@pytest.fixture
def evidence():
    return {
        "lines": list(LINES),
        "prompt": json.dumps(
            dict(enumerate(LINES, 1))
        ),
        "source_url": URL,
    }


def selection(**changes):
    return json.dumps({
        "is_job": True,
        "title_line": 1,
        "company_line": 2,
        "location_line": 3,
        "description_lines": [4, 5],
        **changes,
    })


def test_extract_from_source_lines(evidence):
    result = extraction.reconstruct(
        selection(),
        evidence,
    )

    assert result["title"] == "Software Engineer"
    assert result["company"] == "Synthetic Technology"
    assert result["location"] == "United States"
    assert result["description"] == chr(10).join(
        LINES[3:]
    )
    assert result["posting_verified"] is False
    assert result["work_mode"] == "unknown"


def test_not_a_job(evidence):
    assert extraction.reconstruct(
        selection(is_job=False),
        evidence,
    ) is None


@pytest.mark.parametrize("changes", [
    {"title_line": 99},
    {"title_line": 0},
    {"company_line": 0},
    {"company_line": 1},
    {"description_lines": [4, 4]},
    {"description_lines": [5, 4]},
    {"description_lines": [99]},
    {"description_lines": []},
    {"description_lines": [True, 5]},
    {"invented_salary": 200000},
])
def test_invalid_selection_rejected(
    evidence, changes,
):
    with pytest.raises(ValueError):
        extraction.reconstruct(
            selection(**changes),
            evidence,
        )


def test_source_evidence_mismatch(evidence):
    evidence["lines"][0] = "Different job"

    with pytest.raises(ValueError):
        extraction.reconstruct(
            selection(),
            evidence,
        )


def test_signed_extraction_contract(evidence):
    payload = {"prompt": evidence["prompt"]}

    assert validate_payload(
        "public_job_extraction_v1",
        "public",
        payload,
    ) == payload


def test_private_classification_denied(evidence):
    with pytest.raises(GatewayDenied):
        validate_payload(
            "public_job_extraction_v1",
            "personal",
            {"prompt": evidence["prompt"]},
        )


def test_sensitive_evidence_denied():
    with pytest.raises(GatewayDenied):
        extraction.validate_prompt(
            json.dumps({
                "1": "synthetic@example.com"
            })
        )


def test_duplicate_prompt_fields_denied():
    with pytest.raises(GatewayDenied):
        extraction.validate_prompt(
            '{"1":"first","1":"second"}'
        )


@pytest.fixture
def fallback_environment(
    authenticated_environment,
    monkeypatch,
):
    client, _, _, path, _ = authenticated_environment

    def retrieve(
        url,
        *,
        check_permission,
        allow_evidence=False,
    ):
        check_permission()

        if not allow_evidence:
            raise public_job_page.PageUnavailable(
                "Synthetic extraction failure",
                reason="extraction_failed",
            )

        return {
            "public_evidence": {
                "text": chr(10).join(LINES),
                "truncated": False,
                "posting_verified": False,
                "evidence_kind": "visible_public_text",
                "final_url": URL,
            },
        }

    monkeypatch.setattr(
        public_job_page,
        "retrieve_bounded",
        retrieve,
    )

    return client, path


def test_api_returns_unverified_candidate(
    fallback_environment,
    monkeypatch,
    evidence,
):
    client, path = fallback_environment

    calls = []

    def extract(
        user_id,
        captured,
        selected_path,
        *,
        approved,
        check_session,
    ):
        assert user_id == 1
        assert approved is True

        check_session()

        calls.append(captured)

        return {
            "status": "candidate_extracted",
            "candidate": extraction.reconstruct(
                selection(),
                evidence,
            ),
            "availability_verified": False,
        }

    monkeypatch.setattr(
        service,
        "extract_public_job",
        extract,
    )

    response = client.post(
        "/api/v1/career/import",
        json={
            "action": "retrieve",
            "original_url": URL,
            "analyze_public": True,
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["job"] is None
    assert result["reason"] == "ai_extraction_required"
    assert result["ai_extraction"]["status"] == (
        "candidate_extracted"
    )
    assert result["ai_extraction"]["candidate"][
        "posting_verified"
    ] is False
    assert len(calls) == 1

    with connect(path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM job_listings "
            "WHERE posting_url = ?",
            (URL,),
        ).fetchone()[0] == 0


def test_no_ai_without_opt_in(
    fallback_environment,
    monkeypatch,
):
    client, _ = fallback_environment

    def forbidden(*args, **kwargs):
        raise AssertionError(
            "Unexpected AI extraction"
        )

    monkeypatch.setattr(
        service,
        "extract_public_job",
        forbidden,
    )

    response = client.post(
        "/api/v1/career/import",
        json={
            "action": "retrieve",
            "original_url": URL,
            "analyze_public": False,
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["job"] is None
    assert result["reason"] == "extraction_failed"
    assert "ai_extraction" not in result


def test_ai_unavailable_preserves_manual_fallback(
    fallback_environment,
    monkeypatch,
):
    client, _ = fallback_environment

    def denied(*args, **kwargs):
        raise GatewayDenied(
            "Synthetic cloud denial"
        )

    monkeypatch.setattr(
        service,
        "extract_public_job",
        denied,
    )

    response = client.post(
        "/api/v1/career/import",
        json={
            "action": "retrieve",
            "original_url": URL,
            "analyze_public": True,
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["job"] is None
    assert result["ai_extraction"]["status"] == (
        "ai_unavailable"
    )
