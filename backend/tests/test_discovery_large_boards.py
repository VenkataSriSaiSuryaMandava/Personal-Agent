"""Bounded metadata-only employer discovery regression tests."""

import json

import pytest

from aegis.schemas.discovery import JobSourceInput
from aegis.services.job_provider_registry import (
    provider_endpoint,
)
from aegis.services.job_adapters import (
    normalize_response,
    safe_link,
)


@pytest.mark.parametrize("board", [
    "anthropic", "databricks",
])
def test_metadata_only_endpoint(board):
    source = JobSourceInput(
        provider="greenhouse",
        board=board,
        company=board.title(),
    )

    assert provider_endpoint(source) == (
        "https://boards-api.greenhouse.io"
        f"/v1/boards/{board}/jobs"
    )


@pytest.mark.parametrize("board", [
    "stripe", "discord", "example",
])
def test_existing_full_content_endpoint_retained(board):
    source = JobSourceInput(
        provider="greenhouse",
        board=board,
        company=board.title(),
    )

    assert provider_endpoint(source) == (
        "https://boards-api.greenhouse.io"
        f"/v1/boards/{board}/jobs?content=true"
    )


def test_databricks_posting_url():
    url = (
        "https://databricks.com"
        "/company/careers/open-positions/job"
        "?gh_jid=8805655002"
    )

    assert safe_link(
        url, "greenhouse", "databricks", "8805655002",
    ) == url

    assert not safe_link(
        url, "greenhouse", "databricks", "123",
    )

    assert not safe_link(
        url, "greenhouse", "other-company", "8805655002",
    )


@pytest.mark.parametrize("url", [
    "https://databricks.com.evil.example/company/careers/open-positions/job?gh_jid=123",
    "https://databricks.com:8443/company/careers/open-positions/job?gh_jid=123",
    "https://databricks.com/company/careers/open-positions/job?gh_jid=123&redirect=evil",
    "https://databricks.com/company/careers/open-positions/job?gh_jid=123#fragment",
    "https://databricks.com/other-path?gh_jid=123",
    "https://user@databricks.com/company/careers/open-positions/job?gh_jid=123",
])
def test_unsafe_databricks_posting_rejected(url):
    assert not safe_link(
        url, "greenhouse", "databricks", "123",
    )


@pytest.mark.parametrize("board,url", [
    (
        "anthropic",
        "https://job-boards.greenhouse.io/anthropic/jobs/123",
    ),
    (
        "databricks",
        "https://databricks.com/company/careers/open-positions/job?gh_jid=123",
    ),
])
def test_metadata_only_normalization(board, url):
    source = JobSourceInput(
        provider="greenhouse",
        board=board,
        company=board.title(),
    )

    raw = json.dumps({
        "jobs": [{
            "id": 123,
            "title": "Synthetic Software Engineer",
            "location": {"name": "California"},
            "absolute_url": url,
        }],
        "meta": {"total": 1},
    }).encode("utf-8")

    jobs = normalize_response(source, raw)

    assert len(jobs) == 1

    job = jobs[0]

    assert job.external_id == "123"
    assert job.posting_url == url
    assert job.description == ""
    assert job.department == ""
    assert job.work_mode == "unknown"
