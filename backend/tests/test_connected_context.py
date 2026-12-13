import json
import tempfile
from threading import Thread
from uuid import uuid4

import pytest

from aegis.distributed import context_host, context_server, skills
from aegis.security.gateway import ProviderUnavailable
from aegis.storage.settings import ApplicationSettings, save_settings


@pytest.fixture
def connected(authenticated_environment, monkeypatch):
    monkeypatch.setenv("AEGIS_CONTEXT_SERVICE", "1")
    monkeypatch.setenv("AEGIS_RUNTIME_MODE", "private")
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("AEGIS_DEMO_MODE", "0")
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        address = directory + "/context.sock"
        monkeypatch.setattr(context_host, "ADDRESS", address)
        with context_server.Server(address, context_server.Session) as server:
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            try:
                yield authenticated_environment[0], authenticated_environment[3]
            finally:
                server.shutdown()
                thread.join()


def select(client, **extra):
    result = client.post("/api/v1/workspaces/memory", json={
        "title": "Synthetic preference", "status": "active", "notes": "Compact replies",
        "reference": "excluded", **extra})
    assert result.status_code == 200
    return {"memory_id": result.json()["id"], "expected_revision": 1}


URL = "/api/v1/workspaces/memory/context"


def test_memory_preview_and_persistent_run(connected):
    client, path = connected
    body = select(client)
    result = client.post(URL, json=body)
    assert result.status_code == 200
    assert "excluded" not in result.text
    assert json.loads(json.loads(result.json()["transcript"])["message"])["notes"] == "Compact replies"
    assert "no-store" in result.headers["cache-control"]
    run = client.post("/api/v1/workflows", json={"workflow_type":"memory_context",
                      "target_id":body["memory_id"], "request_key":str(uuid4())})
    assert run.status_code == 200
    done = client.post("/api/v1/workflows/" + run.json()["id"] + "/execute")
    assert done.json()["status"] == "completed"
    assert done.json()["steps"][0]["output"]["input_bytes"] == result.json()["input_bytes"]
    assert "Compact replies" not in done.text
    save_settings(ApplicationSettings(emergency_stop=True), 1, path)
    assert client.post(URL, json=body).status_code == 403


def test_memory_denials(connected, monkeypatch):
    client, path = connected
    body = select(client)
    assert client.post(URL, json={**body,"expected_revision":2}).status_code == 404
    assert client.post(URL, json={**body,"provider":"gemini"}).status_code == 422
    assert client.post(URL, json=select(client,status="archived")).status_code == 404
    assert client.post(URL, json=select(client,notes="x"*4001)).status_code == 422
    assert client.post(URL, json=body, headers={"Authorization":"Bearer invalid"}).status_code == 401
    monkeypatch.setenv("AEGIS_PUBLIC_DEMO", "1")
    assert client.post(URL, json=body).status_code == 403


def test_no_fallback_and_skill_integrity(connected, monkeypatch):
    args = {"message":"demo","history":[]}
    assert context_host.invoke("context-assembly", args)["input_bytes"] == 4
    with pytest.raises(ProviderUnavailable):
        context_host.invoke("../../untrusted", args)
    monkeypatch.setattr(context_host, "ADDRESS", "/nonexistent/missing.sock")
    with pytest.raises(ProviderUnavailable):
        context_host.invoke("context-assembly", args)
    monkeypatch.setattr(skills, "SKILLS", {"memory-context":("1.0.0","context.assemble","bad")})
    with pytest.raises(ValueError):
        skills.reviewed_tool("memory-context")


@pytest.mark.parametrize("value", [True, 1.0])
def test_reject_non_integer_context_metrics(connected, monkeypatch, value):
    from aegis.distributed import context_mcp

    original = context_mcp.assemble

    def malformed(arguments):
        from threading import current_thread, main_thread
        result = original(arguments)
        if current_thread() is not main_thread():
            result["input_bytes"] = value
        return result

    monkeypatch.setattr(context_mcp, "assemble", malformed)
    with pytest.raises(ProviderUnavailable):
        context_host.invoke("memory-context", {"message": "x", "history": []})
