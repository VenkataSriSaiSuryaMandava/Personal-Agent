from aegis.services.job_search_filters import (
    sponsorship_evidence,
    annual_salary_evidence,
    industry_evidence,
    evidence_matches,
)


def test_explicit_sponsorship():
    assert sponsorship_evidence(
        "Visa sponsorship is available."
    ) == "available"

    assert sponsorship_evidence(
        "Visa sponsorship is not available."
    ) == "unavailable"

    assert sponsorship_evidence(
        "We cannot provide visa sponsorship."
    ) == "unavailable"


def test_unknown_sponsorship():
    for text in (
        "",
        "Equal opportunity employer.",
        "Visa sponsorship may be available.",
        "Visa sponsorship is available. "
        "Visa sponsorship is not available.",
    ):
        assert sponsorship_evidence(text) == "unknown"


def test_salary_evidence():
    assert annual_salary_evidence(
        "$100,000 - $150,000 annually"
    ) == (100000, 150000)

    assert annual_salary_evidence(
        "$100k - $150k per year"
    ) == (100000, 150000)

    assert annual_salary_evidence(
        "$40 - $60 per hour"
    ) is None

    assert annual_salary_evidence(
        "CAD $100,000 - $150,000 annually"
    ) is None


def test_industry_evidence():
    assert industry_evidence(
        "Industry: Financial Services"
    ) == "financial services"

    assert industry_evidence(
        "Experience with financial services preferred"
    ) is None


def test_combined_evidence():
    description = "\n".join([
        "Visa sponsorship is available.",
        "$100,000 - $150,000 annually",
        "Industry: Technology",
    ])

    assert evidence_matches(
        description,
        sponsorship="available",
        salary_min=120000,
        salary_max=160000,
        industry="technology",
    )

    assert not evidence_matches(
        description,
        sponsorship="unavailable",
    )

    assert not evidence_matches(
        description, salary_min=200000
    )

    assert not evidence_matches(
        "", salary_min=100000
    )

    assert evidence_matches(
        "", sponsorship="unknown"
    )
