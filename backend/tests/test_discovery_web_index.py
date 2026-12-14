import json
from types import SimpleNamespace

import pytest

from aegis.services import web_source_index as index
from aegis.services import live_source_discovery as live


COLLECTION = "CC-MAIN-2026-49"
HOST = "jobs.lever.co"


def archive(*records):
    return bytes([10]).join(
        json.dumps(record).encode()
        for record in records
    )


def test_route():
    route = index.index_route(
        COLLECTION, HOST, 0,
    )

    assert route.startswith(
        "/" + COLLECTION + "-index?"
    )

    assert index.validate_route(route) == route


@pytest.mark.parametrize("collection,host,page", [
    ("invalid", HOST, 0),
    (COLLECTION, "evil.example", 0),
    (COLLECTION, HOST, True),
    (COLLECTION, HOST, -1),
    (COLLECTION, HOST, 100000),
])
def test_invalid_route(collection, host, page):
    with pytest.raises(ValueError):
        index.index_route(collection, host, page)


@pytest.mark.parametrize("route", [
    "https://evil.example/",
    "//evil.example/",
    "/private",
    "/collinfo.json?secret=value",
])
def test_arbitrary_destination_denied(route):
    with pytest.raises(ValueError):
        index.validate_route(route)


def test_archive_normalization():
    raw = archive(
        {
            "status": "200",
            "url": "https://jobs.lever.co/synthetic?a=secret",
        },
        {
            "status": "200",
            "url": "https://jobs.lever.co/synthetic",
        },
        {
            "status": "404",
            "url": "https://jobs.lever.co/closed",
        },
        {
            "status": "200",
            "url": "https://evil.example/synthetic",
        },
        {
            "status": "200",
            "url": "https://jobs.lever.co/other",
        },
    )

    result = index.parse_index(raw, HOST)

    assert result["archive_rows"] == 5
    assert result["rejected_rows"] == 2

    assert result["references"] == [
        "https://jobs.lever.co/synthetic",
        "https://jobs.lever.co/other",
    ]


def test_malformed_archive():
    raw = bytes([10]).join([
        b"not-json",
        b'{"url":"https://jobs.lever.co/a","status":"200","status":"404"}',
        b'{"status":"200","url":null}',
    ])

    result = index.parse_index(raw, HOST)

    assert result["references"] == []
    assert result["rejected_rows"] == 3


def test_response_size_limit():
    with pytest.raises(ValueError):
        index.parse_index(
            b"x" * (index.MAX_BYTES + 1),
            HOST,
        )


def test_latest_collection(monkeypatch):
    monkeypatch.setattr(
        index,
        "fetch",
        lambda *args: json.dumps([
            {"id": "CC-MAIN-2025-40"},
            {"id": "CC-MAIN-2026-49"},
            {
                "id": "invalid",
                "cdx-api": "https://evil.example/",
            },
        ]).encode(),
    )

    assert index.latest_collection(
        lambda: None
    ) == COLLECTION


def test_cooldown(monkeypatch):
    monkeypatch.setattr(index, "LAST_REQUEST", None)

    calls = []

    def fake_run(*args, **kwargs):
        calls.append(kwargs)

        return SimpleNamespace(
            returncode=0,
            stdout=b"[]",
        )

    monkeypatch.setattr(
        index.subprocess, "run", fake_run,
    )

    index.fetch(
        "/collinfo.json", lambda: None,
    )

    with pytest.raises(index.IndexCooldown):
        index.fetch(
            "/collinfo.json", lambda: None,
        )

    assert len(calls) == 1

    assert calls[0]["env"] == {
        "PYTHONIOENCODING": "utf-8",
    }


def test_provider_cooldown(monkeypatch):
    monkeypatch.setattr(index, "LAST_REQUEST", None)

    monkeypatch.setattr(
        index.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=29,
            stdout=b"",
        ),
    )

    with pytest.raises(index.IndexCooldown):
        index.fetch(
            "/collinfo.json", lambda: None,
        )


@pytest.fixture
def private_runtime(monkeypatch):
    monkeypatch.setattr(
        live, "public_runtime", lambda: False,
    )

    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")

    monkeypatch.setattr(
        live,
        "require_discovery_enabled",
        lambda path: None,
    )

    monkeypatch.setattr(
        live.discovery,
        "list_sources",
        lambda user_id, path: [],
    )


def test_live_source_discovery(
    private_runtime, monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        index,
        "fetch",
        lambda *args: archive({
            "status": "200",
            "url": "https://jobs.lever.co/synthetic",
        }),
    )

    result = live.discover_live_sources(
        1,
        COLLECTION,
        HOST,
        0,
        lambda: None,
        tmp_path / "synthetic.db",
    )

    assert result["new_count"] == 1
    assert result["archive_only"] is True
    assert result["coverage_complete"] is False
    assert result["live_jobs_verified"] == 0
    assert result["sources_created"] == 0


def test_guest_denied(
    private_runtime, monkeypatch, tmp_path,
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Network access forbidden")

    monkeypatch.setattr(
        index, "fetch", forbidden,
    )

    with pytest.raises(PermissionError):
        live.discover_live_sources(
            2,
            COLLECTION,
            HOST,
            0,
            lambda: None,
            tmp_path / "synthetic.db",
        )


def test_revoked_permission(
    private_runtime, monkeypatch, tmp_path,
):
    def denied():
        raise PermissionError("Session revoked")

    def forbidden(*args, **kwargs):
        raise AssertionError("Network access forbidden")

    monkeypatch.setattr(
        index, "fetch", forbidden,
    )

    with pytest.raises(PermissionError):
        live.discover_live_sources(
            1,
            COLLECTION,
            HOST,
            0,
            denied,
            tmp_path / "synthetic.db",
        )
