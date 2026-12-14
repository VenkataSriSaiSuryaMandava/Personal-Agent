import pytest

from aegis.services.public_job_page import (
    PageUnavailable,
    extract_visible_evidence,
)
from aegis.services.public_job_evidence import (
    prepare_evidence,
)


DESCRIPTION = (
    "Software Engineer position in the United States. "
    "Responsibilities include developing software, "
    "testing systems and maintaining reliable services."
)


def test_visible_evidence():
    evidence = extract_visible_evidence(
        "<main><h1>Software Engineer</h1>"
        "<p>" + DESCRIPTION + "</p></main>"
    )

    assert "Software Engineer" in evidence["text"]
    assert evidence["posting_verified"] is False
    assert evidence["truncated"] is False


def test_hidden_content_excluded():
    evidence = extract_visible_evidence(
        "<main><p>" + DESCRIPTION + "</p>"
        "<script>hidden-script</script>"
        "<style>hidden-style</style>"
        "<div hidden>hidden-block</div>"
        "<div aria-hidden='true'>hidden-aria</div>"
        "<div style='display: none'>hidden-inline</div>"
        "<div style='visibility:hidden'>hidden-visibility</div>"
        "<form>hidden-form</form>"
        "<nav>hidden-navigation</nav>"
        "</main>"
    )

    assert "hidden-" not in evidence["text"]


def test_insufficient_page_evidence():
    with pytest.raises(PageUnavailable):
        extract_visible_evidence(
            "<main>Loading...</main>"
        )


def test_evidence_limit():
    evidence = extract_visible_evidence(
        "<main>" + ("x" * 30000) + "</main>"
    )

    assert evidence["truncated"] is True
    assert len(evidence["text"]) <= 24000


def test_prepare_public_evidence():
    captured = extract_visible_evidence(
        "<main><p>" + DESCRIPTION + "</p></main>"
    )

    captured["final_url"] = (
        "https://example.com/careers/synthetic-job"
    )

    result = prepare_evidence(captured)

    assert result["lines"]
    assert result["posting_verified"] is False
    assert len(result["content_sha256"]) == 64


def test_contact_details_removed():
    captured = extract_visible_evidence(
        "<main><p>" + DESCRIPTION +
        " Contact synthetic@example.com for information."
        "</p></main>"
    )

    captured["final_url"] = (
        "https://example.com/careers/synthetic-job"
    )

    result = prepare_evidence(captured)

    assert "synthetic@example.com" not in result["prompt"]


def test_truncated_evidence_denied():
    captured = {
        "text": DESCRIPTION,
        "truncated": True,
        "posting_verified": False,
        "evidence_kind": "visible_public_text",
        "final_url": "https://example.com/job",
    }

    with pytest.raises(ValueError):
        prepare_evidence(captured)


def test_false_verified_claim_denied():
    captured = {
        "text": DESCRIPTION,
        "truncated": False,
        "posting_verified": True,
        "evidence_kind": "visible_public_text",
        "final_url": "https://example.com/job",
    }

    with pytest.raises(ValueError):
        prepare_evidence(captured)
