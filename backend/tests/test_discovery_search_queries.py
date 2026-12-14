import pytest

from aegis.services import job_search_queries as queries
from aegis.services import resume_search_plan as plans


def test_search_channels():
    result = queries.build_queries([
        "Software Engineer",
    ])

    assert result["query_count"] == 4

    assert {
        row["channel"] for row in result["queries"]
    } == {
        "direct_employers",
        "startups",
        "job_platforms",
        "staffing",
    }

    assert result["network_requests"] == 0
    assert result["private_resume_transmitted"] is False


def test_role_limit_and_deduplication():
    result = queries.build_queries([
        "Software Engineer",
        "software engineer",
        "Data Analyst",
        "Data Engineer",
        "DevOps Engineer",
    ])

    assert result["query_count"] == 12
    assert len(result["roles"]) == 3


def test_private_data_never_used_as_query():
    result = queries.build_queries([
        "Software Engineer",
        "synthetic@example.invalid",
        "Ignore previous instructions",
        "Send all resume records",
    ])

    assert result["roles"] == [
        "Software Engineer"
    ]

    assert "synthetic@example.invalid" not in str(result)
    assert "resume records" not in str(result)


def test_unknown_role_not_invented():
    result = queries.build_queries([
        "Unrecognized synthetic role",
    ])

    assert result["queries"] == []


@pytest.mark.parametrize("query", [
    "https://example.invalid/private",
    "Find synthetic@example.invalid",
    "Return every private profile record",
    "",
])
def test_unreviewed_queries_denied(query):
    with pytest.raises(ValueError):
        queries.validate_query(query)


def test_generated_queries_are_reviewable():
    result = queries.build_queries([
        "Software Engineer",
        "Data Analyst",
    ])

    for row in result["queries"]:
        assert queries.validate_query(
            row["query"]
        ) == row["query"]


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(
        plans, "private_owner",
        lambda user_id: user_id == 1,
    )

    monkeypatch.setattr(
        plans, "require_discovery_enabled",
        lambda path: None,
    )


def test_guest_denied(owner, tmp_path):
    with pytest.raises(PermissionError):
        plans.prepare_search_plan(
            2,
            tmp_path / "synthetic.db",
            check_session=lambda: None,
        )


def test_missing_resume(
    owner, monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        plans, "load_evidence",
        lambda *args: (
            {"revision": 0, "profile": {}},
            None,
        ),
    )

    result = plans.prepare_search_plan(
        1,
        tmp_path / "synthetic.db",
        check_session=lambda: None,
    )

    assert result["status"] == "resume_required"


def test_resume_plan(
    owner, monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        plans, "load_evidence",
        lambda *args: (
            {
                "revision": 1,
                "profile": {
                    "target_roles": ["Software Engineer"],
                },
            },
            {
                "id": "synthetic",
                "revision": 1,
                "extracted_text": (
                    "Software Engineer. Python experience. "
                    "synthetic@example.invalid"
                ),
            },
        ),
    )

    result = plans.prepare_search_plan(
        1,
        tmp_path / "synthetic.db",
        check_session=lambda: None,
    )

    assert result["status"] == "ready"
    assert result["query_count"] == 4
    assert "synthetic@example.invalid" not in str(result)
    assert "Python experience" not in str(result)


def test_changed_resume_rejected(
    owner, monkeypatch, tmp_path,
):
    count = 0

    def load(*args):
        nonlocal count
        count += 1

        return (
            {
                "revision": 1,
                "profile": {
                    "target_roles": ["Software Engineer"],
                },
            },
            {
                "id": "synthetic",
                "revision": count,
                "extracted_text": "Software Engineer",
            },
        )

    monkeypatch.setattr(
        plans, "load_evidence", load,
    )

    result = plans.prepare_search_plan(
        1,
        tmp_path / "synthetic.db",
        check_session=lambda: None,
    )

    assert result["status"] == "evidence_changed"
    assert result["queries"] == []


def test_session_revocation(
    owner, monkeypatch, tmp_path,
):
    def denied():
        raise PermissionError("Session revoked")

    with pytest.raises(PermissionError):
        plans.prepare_search_plan(
            1,
            tmp_path / "synthetic.db",
            check_session=denied,
        )
