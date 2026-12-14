import pytest

from aegis.services import source_discovery as engine
from aegis.services import source_discovery_service as service


@pytest.mark.parametrize("url,expected", [
    (
        "https://job-boards.greenhouse.io/figma",
        ("greenhouse", "figma"),
    ),
    (
        "https://boards.greenhouse.io/figma/jobs/12345",
        ("greenhouse", "figma"),
    ),
    (
        "https://jobs.lever.co/collate",
        ("lever", "collate"),
    ),
    (
        "https://jobs.ashbyhq.com/Notion",
        ("ashby", "notion"),
    ),
    (
        "https://jobs.smartrecruiters.com/Synthetic",
        ("smartrecruiters", "Synthetic"),
    ),
    (
        "https://jobs.smartrecruiters.com/Synthetic/12345-engineer",
        ("smartrecruiters", "Synthetic"),
    ),
])
def test_provider_board_recognition(url, expected):
    assert engine.provider_board(url) == expected


def test_deduplicate_board_references():
    urls = [
        "https://job-boards.greenhouse.io/figma",
        "https://boards.greenhouse.io/figma/jobs/12345",
        "https://boards.greenhouse.io/figma/jobs/67890",
        "https://jobs.ashbyhq.com/Notion",
        "https://jobs.ashbyhq.com/notion",
    ]

    result = engine.discover_sources(urls)

    assert result["input_count"] == 5
    assert result["discovered_count"] == 2
    assert result["new_count"] == 2


def test_existing_disabled_source_preserved():
    result = engine.discover_sources(
        ["https://jobs.ashbyhq.com/notion"],
        configured=[
            {
                "provider": "ashby",
                "board": "notion",
                "company": "Synthetic employer",
                "enabled": False,
            },
        ],
    )

    assert result["new_count"] == 0
    assert result["sources"][0]["status"] == "disabled"

    with pytest.raises(ValueError):
        engine.prepare_source(result["sources"][0])


def test_new_source_requires_review():
    result = engine.discover_sources([
        "https://jobs.lever.co/synthetic",
    ])

    candidate = result["sources"][0]

    assert candidate["identity_verified"] is False
    assert candidate["company"] is None

    prepared = engine.prepare_source(candidate)

    assert prepared.enabled is False
    assert prepared.board == "synthetic"


@pytest.mark.parametrize("url", [
    "http://jobs.lever.co/example",
    "https://127.0.0.1/job",
    "https://localhost/job",
    "https://user:password@jobs.lever.co/example",
    "https://jobs.lever.co:443/example",
    "https://jobs.lever.co/example#secret",
    "https://private.internal/job",
])
def test_unsafe_references_rejected(url):
    result = engine.discover_sources([url])

    assert result["rejected_count"] == 1
    assert result["discovered_count"] == 0


@pytest.mark.parametrize("url", [
    "https://careers.microsoft.com/",
    "https://jobs.lever.co.evil.example/example",
    "https://jobs.ashbyhq.com/example/unrecognized",
])
def test_unrecognized_references_not_promoted(url):
    result = engine.discover_sources([url])

    assert result["unsupported_count"] == 1
    assert result["discovered_count"] == 0


def test_reference_identity_mismatch():
    candidate = engine.discover_sources([
        "https://jobs.lever.co/synthetic",
    ])["sources"][0]

    candidate["board"] = "different"

    with pytest.raises(ValueError):
        engine.prepare_source(candidate)


def test_large_source_discovery():
    urls = [
        f"https://jobs.lever.co/synthetic-{index}"
        for index in range(2000)
    ]

    result = engine.discover_sources(urls)

    assert result["discovered_count"] == 2000
    assert result["new_count"] == 2000


def test_input_limit():
    with pytest.raises(ValueError):
        engine.discover_sources(
            ["https://jobs.lever.co/example"] * 5001
        )


@pytest.fixture
def private_runtime(monkeypatch):
    monkeypatch.setattr(
        service, "public_runtime", lambda: False,
    )

    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    monkeypatch.setattr(
        service,
        "require_discovery_enabled",
        lambda path: None,
    )

    monkeypatch.setattr(
        service.discovery,
        "list_sources",
        lambda user_id, path: [],
    )


def test_owner_preview(private_runtime, tmp_path):
    checks = []

    result = service.preview_sources(
        1,
        ["https://jobs.lever.co/synthetic"],
        lambda: checks.append(True),
        tmp_path / "synthetic.db",
        include_seed=True,
    )

    assert result["new_count"] == 11
    assert result["network_requests"] == 0
    assert result["sources_created"] == 0
    assert result["sources_enabled"] == 0
    assert len(checks) == 2


def test_guest_denied(private_runtime, tmp_path):
    with pytest.raises(PermissionError):
        service.preview_sources(
            2, [], lambda: None,
            tmp_path / "synthetic.db",
        )


def test_public_mode_denied(
    private_runtime, monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        service, "public_runtime", lambda: True,
    )

    with pytest.raises(PermissionError):
        service.preview_sources(
            1, [], lambda: None,
            tmp_path / "synthetic.db",
        )


def test_revoked_session_denied(
    private_runtime, tmp_path,
):
    checks = []

    def check():
        checks.append(True)

        if len(checks) > 1:
            raise PermissionError("Session revoked")

    with pytest.raises(PermissionError):
        service.preview_sources(
            1,
            ["https://jobs.lever.co/synthetic"],
            check,
            tmp_path / "synthetic.db",
        )
