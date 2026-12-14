"""Exact posting fallback without relaxing retrieval permissions."""

import pytest

from aegis.services import job_import
from aegis.services import web_job_import


URL = "https://boards.greenhouse.io/synthetic/jobs/12345"


@pytest.fixture
def target():
    return job_import.recognize_job_url(URL)


@pytest.fixture
def cached():
    return {
        "result": "retrieval_required",
        "job": None,
    }


def test_oversized_board_uses_exact_page(
    monkeypatch, tmp_path, target, cached,
):
    calls = []

    def retrieve(
        user_id, selected, path, snapshot,
        check_permission, **kwargs,
    ):
        calls.append((selected, kwargs))

        return {
            "result": "imported",
            "job": {"title": "Synthetic Engineer"},
        }

    monkeypatch.setattr(
        web_job_import, "retrieve_web_job", retrieve,
    )

    result = job_import.retrieve_limited_posting(
        1, target, tmp_path / "synthetic.db",
        cached, lambda: None,
        {
            "result": "manual_required",
            "reason": "retrieval_limited",
        },
    )

    assert result["result"] == "imported"
    assert len(calls) == 1

    assert calls[0][1]["expected_identity"] == (
        "greenhouse", "synthetic", "12345",
    )


@pytest.mark.parametrize("reason", [
    "source_disabled",
    "provider_cooldown",
    "security_rejected",
    "access_restricted",
    "authentication_required",
    "retrieval_failed",
    "posting_not_found",
    "posting_expired",
])
def test_restrictions_never_bypassed(
    monkeypatch, tmp_path, target, cached, reason,
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected public retrieval")

    monkeypatch.setattr(
        web_job_import, "retrieve_web_job", forbidden,
    )

    previous = {
        "result": "manual_required",
        "reason": reason,
    }

    result = job_import.retrieve_limited_posting(
        1, target, tmp_path / "synthetic.db",
        cached, lambda: None, previous,
    )

    assert result == previous


def test_success_not_retrieved_again(
    monkeypatch, tmp_path, target, cached,
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected duplicate retrieval")

    monkeypatch.setattr(
        web_job_import, "retrieve_web_job", forbidden,
    )

    previous = {
        "result": "existing",
        "job": {"title": "Synthetic Engineer"},
    }

    assert job_import.retrieve_limited_posting(
        1, target, tmp_path / "synthetic.db",
        cached, lambda: None, previous,
    ) == previous


@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io/synthetic/jobs/54321",
    "https://boards.greenhouse.io/other/jobs/12345",
    "https://example.invalid/unrelated-job",
])
def test_wrong_posting_redirect_rejected(
    monkeypatch, tmp_path, target, cached, url,
):
    from aegis.services import public_job_page

    monkeypatch.setattr(
        web_job_import,
        "public_runtime",
        lambda: False,
    )

    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    monkeypatch.setattr(
        public_job_page,
        "retrieve_bounded",
        lambda *args, **kwargs: {"final_url": url},
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected persistence")

    monkeypatch.setattr(
        web_job_import, "connect", forbidden,
    )

    result = web_job_import.retrieve_web_job(
        1, target, tmp_path / "synthetic.db",
        cached, lambda: None,
        expected_identity=(
            "greenhouse", "synthetic", "12345",
        ),
    )

    assert result["result"] == "manual_required"
    assert result["reason"] == "extraction_incomplete"


def test_permission_rechecked_before_fallback(
    monkeypatch, tmp_path, target, cached,
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected retrieval")

    monkeypatch.setattr(
        web_job_import, "retrieve_web_job", forbidden,
    )

    def denied():
        raise PermissionError("Synthetic revoked permission")

    with pytest.raises(PermissionError):
        job_import.retrieve_limited_posting(
            1, target, tmp_path / "synthetic.db",
            cached, denied,
            {
                "result": "manual_required",
                "reason": "retrieval_limited",
            },
        )
