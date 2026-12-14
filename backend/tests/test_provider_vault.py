import sqlite3
import time
from contextlib import closing

import pytest

from aegis.distributed import provider_vault
from aegis.distributed.inference_rpc import ReplayGuard
from aegis.security.gateway import GatewayDenied, ProviderUnavailable


def operation(action, current=None, **kwargs):
    if current:
        kwargs.update(provider=current["provider"], revision=current["revision"])
    return provider_vault.VaultRequest(action=action, **kwargs)


def current(vault, provider="gemini", legacy=""):
    return next(row for row in vault.execute(operation("list"), legacy)["connections"]
                if row["provider"] == provider)


def test_import_replace_remove_and_redaction(tmp_path):
    path = tmp_path / "vault.sqlite"
    vault = provider_vault.ProviderVault(path, b"k" * 32)
    legacy = "synthetic-import-credential"
    imported = current(vault, legacy=legacy)
    assert imported["configured"] and not imported["eligible"]
    assert vault.execute(operation("reveal", imported)) == {"credential": legacy}
    credential = "synthetic-replacement-credential"
    vault.execute(operation("replace", imported, credential=credential))

    with pytest.raises(GatewayDenied):
        vault.execute(operation("reveal", imported))
    replaced = current(vault)
    assert vault.execute(operation("reveal", replaced)) == {"credential": credential}
    other_key = provider_vault.ProviderVault(path, b"z" * 32)
    with pytest.raises(ProviderUnavailable):
        other_key.execute(operation("reveal", replaced))
    vault.execute(operation("remove", replaced))
    assert not current(vault, legacy=legacy)["configured"]
    assert all(secret.encode() not in path.read_bytes() for secret in (legacy, credential))
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT action FROM provider_credential_audit ORDER BY id").fetchall() == [
            ("import",), ("reveal",), ("replace",), ("reveal",), ("remove",),
        ]


def test_rpc_reveal_is_signed_and_single_use(tmp_path, monkeypatch):
    vault = provider_vault.ProviderVault(tmp_path / "vault.sqlite", b"k" * 32)
    guard = ReplayGuard(b"r" * 32, tmp_path / "replay.sqlite")
    imported = current(vault, legacy="synthetic-key")
    rechecks = []
    monkeypatch.setattr(provider_vault, "confirm", lambda *args: rechecks.append(args))
    now = int(time.time())
    claims = dict(issued=now, expires=now + 15, nonce="a" * 32, payload={
        "action": "reveal", "provider": "gemini", "revision": imported["revision"],
    })
    envelope = dict(claims=claims, signature=provider_vault.signature(guard.key, claims))

    assert provider_vault.manage(guard, envelope, lambda: vault, "") == {"credential": "synthetic-key"}
    with pytest.raises(GatewayDenied):
        provider_vault.manage(guard, envelope, lambda: vault, "")
    with pytest.raises(GatewayDenied):
        provider_vault.manage(guard, {**envelope, "signature": "bad"}, lambda: vault, "")
    assert len(rechecks) == 2


def test_owner_api_fresh_password_origin_and_revocation(authenticated_environment, tmp_path, monkeypatch):
    from aegis.api import settings
    from conftest import TEST_PASSWORD

    client, auth, token, _, _ = authenticated_environment
    vault = provider_vault.ProviderVault(tmp_path / "vault.sqlite", b"k" * 32)
    imported = current(vault, legacy="synthetic-api-key")
    endpoint = "/api/v1/settings/provider-credentials"

    def remote(request, recheck):
        recheck()
        return vault.execute(request)

    monkeypatch.setattr(settings, "remote_manage", remote)
    ordinary = client.post(endpoint, json={"action": "list"})
    assert ordinary.status_code == 200
    assert "synthetic-api-key" not in ordinary.text
    body = {"action": "reveal", "provider": "gemini", "revision": imported["revision"]}

    assert client.post(endpoint, json=body).status_code == 403
    assert client.post(endpoint, json={**body, "password": "incorrect"}).status_code == 403
    assert client.post(endpoint, json={**body, "password": TEST_PASSWORD},
                       headers={"origin": "https://other.invalid"}).status_code == 403
    revealed = client.post(endpoint, json={**body, "password": TEST_PASSWORD})
    assert revealed.status_code == 200
    assert revealed.headers["cache-control"] == "no-store"
    assert revealed.json() == {"credential": "synthetic-api-key"}

    auth.logout(token)
    assert client.post(endpoint, json={**body, "password": TEST_PASSWORD}).status_code == 401


def test_owner_api_rate_limit_and_public_denial(authenticated_environment, monkeypatch):
    client, _, _, _, _ = authenticated_environment
    endpoint = "/api/v1/settings/provider-credentials"
    body = {"action": "reveal", "provider": "gemini", "revision": "a" * 32, "password": "wrong"}
    for _ in range(5):
        assert client.post(endpoint, json=body).status_code == 403
    assert client.post(endpoint, json=body).status_code == 429
    monkeypatch.setattr("aegis.api.settings.public_runtime", lambda: True)
    assert client.post(endpoint, json={"action": "list"}).status_code == 403
