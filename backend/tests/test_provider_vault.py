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


def test_validate_owner_and_fail_closed(authenticated_environment, tmp_path, monkeypatch):
    from conftest import TEST_PASSWORD
    from aegis.api import settings
    from aegis.services import gemini_notes
    from aegis.models.registry import GEMINI_MODEL

    client = authenticated_environment[0]
    vault = provider_vault.ProviderVault(tmp_path / "synthetic.sqlite", b"x" * 32)
    imported = current(vault, legacy="synthetic-provider")
    synthetic = "synthetic-replacement"
    vault.execute(operation("replace", imported, credential=synthetic))
    replaced = current(vault)
    assert replaced["model"] == GEMINI_MODEL and not replaced["enabled"]

    def manage(request, recheck):
        recheck()
        return vault.execute(request)

    monkeypatch.setattr(settings, "remote_manage", manage)
    url = "/api/v1/settings/provider-credentials"
    body = {"action":"validate","provider":"gemini","revision":replaced["revision"]}
    assert client.post(url,json=body).status_code == 403
    assert client.post(url,json={**body,"password":"incorrect"}).status_code == 403
    assert client.post(url,json={**body,"password":TEST_PASSWORD},
                       headers={"origin":"https://other.invalid"}).status_code == 403
    assert client.post(url,json={**body,"password":TEST_PASSWORD,"enabled":True}).status_code==422
    reply = client.post(url,json={**body,"password":TEST_PASSWORD})
    assert reply.status_code == 200 and reply.json()=={"failure":"review"}
    assert synthetic not in reply.text and "attempt" not in reply.text
    state = client.post(url,json={"action":"list"}).json()["connections"][0]
    assert not state["validated"] and state["recommended_model"] == GEMINI_MODEL
    assert not state["eligible"]
    assert current(vault)["revision"] == replaced["revision"]
    with pytest.raises(GatewayDenied):
        vault.reviewed_credential()
    with pytest.raises(GatewayDenied):
        vault.execute(operation("validate",imported))
    with pytest.raises(ValueError):
        vault.execute(operation("validate",current(vault,provider="groq")))
    monkeypatch.setattr(gemini_notes,"check_enabled",lambda: (_ for _ in ()).throw(GatewayDenied()))
    assert gemini_notes.validate_connection(operation("validate",replaced),lambda: None,
        lambda *args: {"reviewed":True}) == {"failure":"controls"}


def test_quota_cannot_reset_on_new_key_or_restart(tmp_path):
    from aegis.security.rate_limit import (
        GEMINI_RPM,
        GEMINI_RPD,
        RateLimitExceeded,
        reserve_usage,
    )

    assert GEMINI_RPM == 15
    assert GEMINI_RPD == 500

    path = tmp_path / "ledger.db"
    ReplayGuard(b"q" * 32, path)

    start = 1999990000

    policy = {
        "quota_group": "gemini",
        "per_minute": GEMINI_RPM,
        "per_day": GEMINI_RPD,
    }

    for index in range(GEMINI_RPD):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            reserve_usage(
                db,
                start + index // GEMINI_RPM * 61,
                **policy,
            )

    # Reinitialize the Gateway ledger with a different
    # signing key. Existing quota reservations must survive.
    ReplayGuard(b"r" * 32, path)

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        count = db.execute(
            "SELECT COUNT(*) FROM api_usage WHERE provider = ?",
            ("gemini",),
        ).fetchone()[0]

        assert count == GEMINI_RPD

        with pytest.raises(
            RateLimitExceeded,
            match="Daily limit reached",
        ):
            reserve_usage(db, start + 3600, **policy)
