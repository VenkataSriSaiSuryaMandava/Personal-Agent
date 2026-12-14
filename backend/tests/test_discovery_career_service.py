"""Career discovery boundaries and ranking regression."""

from types import SimpleNamespace

import pytest

from aegis.services import resume_discovery


def test_import_only_sources_excluded(monkeypatch):
    monkeypatch.setattr(
        resume_discovery,
        "PROVIDERS",
        {
            "greenhouse": SimpleNamespace(enabled=True),
            "lever": SimpleNamespace(enabled=False),
        },
    )

    sources = [
        {
            "id": "eligible",
            "provider": "greenhouse",
            "enabled": True,
            "import_only": False,
        },
        {
            "id": "import-only",
            "provider": "greenhouse",
            "enabled": True,
            "import_only": True,
        },
        {
            "id": "disabled-source",
            "provider": "greenhouse",
            "enabled": False,
        },
        {
            "id": "disabled-provider",
            "provider": "lever",
            "enabled": True,
        },
        {
            "id": "manual",
            "provider": "manual",
            "enabled": True,
        },
    ]

    result = resume_discovery.eligible_refresh_sources(sources)

    assert [row["id"] for row in result] == ["eligible"]


def candidate(identifier, title, score, coverage):
    return {
        "id": identifier,
        "title": title,
        "resume_match": {
            "score": score,
            "evidence_coverage": coverage,
        },
    }


@pytest.mark.parametrize("rows,expected", [
    (
        [
            candidate("unknown", "Engineer", None, 90),
            candidate("known", "Engineer", 0, 100),
        ],
        ["known", "unknown"],
    ),
    (
        [
            candidate("lower", "Engineer", 60, 100),
            candidate("higher", "Engineer", 80, 60),
        ],
        ["higher", "lower"],
    ),
    (
        [
            candidate("lower", "Engineer", 80, 60),
            candidate("higher", "Engineer", 80, 90),
        ],
        ["higher", "lower"],
    ),
    (
        [
            candidate("3", "Systems Engineer", 80, 90),
            candidate("2", "Backend Engineer", 80, 90),
            candidate("1", "backend engineer", 80, 90),
        ],
        ["1", "2", "3"],
    ),
])
def test_candidate_ranking(rows, expected):
    for ordered in (rows, list(reversed(rows))):
        assert [
            row["id"]
            for row in sorted(
                ordered,
                key=resume_discovery.ranking_key,
            )
        ] == expected


@pytest.fixture
def evidence():
    return {
        "revision": 4,
    }, {
        "id": "synthetic",
        "revision": 2,
        "extracted_text": "Python experience",
    }


def test_evidence_content_change_detected(evidence):
    profile, resume = evidence

    original = resume_discovery.evidence_version(
        profile, resume,
    )

    changed = resume_discovery.evidence_version(
        profile,
        {
            **resume,
            "extracted_text": "SQL experience",
        },
    )

    assert changed != original


def test_resume_removal_detected(evidence):
    profile, resume = evidence

    assert resume_discovery.evidence_version(
        profile, resume,
    ) != resume_discovery.evidence_version(
        profile, None,
    )


def test_evidence_version_stable(evidence):
    profile, resume = evidence

    assert resume_discovery.evidence_version(
        profile, resume,
    ) == resume_discovery.evidence_version(
        dict(profile), dict(resume),
    )
