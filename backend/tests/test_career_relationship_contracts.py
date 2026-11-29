import json

import pytest

from aegis.storage.database import connect


BASE = "/api/v1/workspaces"


def record(title, status, **kwargs):
    return {
        "title": title,
        "status": status,
        "detail": "",
        "notes": "",
        "reference": "",
        "scheduled_at": "",
        "priority": "normal",
        **kwargs,
    }


def test_company_profile_round_trip(authenticated_environment):
    client, _, _, _, _ = authenticated_environment

    payload = record(
        "Synthetic Company",
        "planned",
        detail="Career company profile",
        reference="career-company:v1:https://example.com/",
        notes="Synthetic company notes",
    )

    response = client.post(
        BASE + "/research",
        json=payload,
    )

    assert response.status_code == 200

    saved = response.json()

    page = client.get(BASE + "/research").json()

    assert any(
        item["id"] == saved["id"]
        and item["reference"] == payload["reference"]
        for item in page["records"]
    )


def test_contact_round_trip(authenticated_environment):
    client, _, _, _, _ = authenticated_environment

    person = {
        "name": "Synthetic Recruiter",
        "company": "Synthetic Company",
        "title": "Recruiter",
        "kind": "Recruiter",
        "email": "recruiter@example.com",
        "profileUrl": "https://example.com/profile",
        "notes": "",
        "applicationId": "",
        "applicationRole": "",
    }

    response = client.post(
        BASE + "/research",
        json=record(
            person["name"],
            "planned",
            detail=person["company"],
            notes=json.dumps(person),
            reference="career-contact:v1:" + person["profileUrl"],
        ),
    )

    assert response.status_code == 200

    saved = response.json()

    assert json.loads(saved["notes"]) == person


def test_outreach_email_shared_record(authenticated_environment):
    client, _, _, path, _ = authenticated_environment

    payload = record(
        "Synthetic outreach",
        "draft",
        detail="recruiter@example.com",
        notes="Synthetic message. Nothing sent.",
        reference="career-outreach:Synthetic Company",
    )

    response = client.post(
        BASE + "/email",
        json=payload,
    )

    assert response.status_code == 200

    saved = response.json()

    page = client.get(BASE + "/email").json()

    assert any(
        item["id"] == saved["id"]
        and item["notes"] == payload["notes"]
        for item in page["records"]
    )

    with connect(path) as connection:
        row = connection.execute(
            "SELECT workspace, payload FROM workspace_records "
            "WHERE id = ? AND user_id = 1",
            (saved["id"],),
        ).fetchone()

        assert row["workspace"] == "email"
        assert json.loads(row["payload"])["status"] == "draft"


def test_outreach_revision_conflict(authenticated_environment):
    client, _, _, _, _ = authenticated_environment

    payload = record(
        "Synthetic outreach",
        "draft",
        reference="career-outreach:Synthetic Company",
    )

    created = client.post(
        BASE + "/email",
        json=payload,
    )

    assert created.status_code == 200

    saved = created.json()
    endpoint = BASE + "/email/" + saved["id"]

    updated = {
        **payload,
        "notes": "Updated message",
        "expected_revision": saved["revision"],
    }

    first = client.patch(endpoint, json=updated)

    assert first.status_code == 200

    stale = client.patch(endpoint, json=updated)

    assert stale.status_code == 409


@pytest.mark.parametrize("workspace,payload", [
    ("research", record("Invalid status", "saved")),
    ("email", record("Invalid status", "sent")),
    ("email", record("x" * 161, "draft")),
    ("email", record("Oversize", "draft", notes="x" * 8001)),
    ("research", record("Oversize", "planned", reference="x" * 2001)),
])
def test_invalid_contracts_rejected(
    authenticated_environment,
    workspace,
    payload,
):
    client, _, _, _, _ = authenticated_environment

    response = client.post(
        BASE + "/" + workspace,
        json=payload,
    )

    assert response.status_code == 422
