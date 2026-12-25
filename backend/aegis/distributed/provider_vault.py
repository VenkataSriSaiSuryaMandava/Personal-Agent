"""Gateway-local encrypted credential storage and single-use management RPC."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import ssl
import stat
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from typing import Literal

from aegis.distributed.dispatch import confirm, pending
from aegis.distributed.inference_rpc import URL, canonical, load_key
from aegis.models.gemini import RejectRedirects, unique_fields
from aegis.security.gateway import GatewayDenied, ProviderUnavailable

PATH = "/internal/v1/provider-vault"
PROVIDERS = ("gemini", "groq", "openrouter", "omniroute", "freellmapi")
Provider = Literal["gemini", "groq", "openrouter", "omniroute", "freellmapi"]


class VaultRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["validate", "list", "replace", "remove", "reveal", "configure"]
    provider: Provider | None = None
    revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    credential: SecretStr | None = None
    model: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127}$")
    enabled: bool = False

    def validate_operation(self):
        if self.action == "list":
            if self.model_fields_set != {"action"}:
                raise ValueError()
            return
        if self.provider is None or self.revision is None:
            raise ValueError()
        if self.action == "replace":
            if self.credential is None:
                raise ValueError()
            value = self.credential.get_secret_value()
            if not 1 <= len(value) <= 2048 or any(not 33 <= ord(c) <= 126 for c in value):
                raise ValueError()
        elif self.credential is not None:
            raise ValueError()
        if self.action == "validate":
            if self.provider != "gemini" or self.model_fields_set != {"provider", "revision", "action"}:
                raise ValueError()
        if self.action == "configure":
            if self.enabled and self.model is None:
                raise ValueError()
        elif self.model is not None or self.enabled:
            raise ValueError()


class ProviderVault:
    def __init__(self, path, key):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if len(key) != 32:
            raise ValueError()
        self.path = path
        self.cipher = AESGCM(key)
        descriptor = os.open(path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError("Provider vault must be private")
        finally:
            os.close(descriptor)

    def execute(self, request, legacy_gemini="", *, now=None):
        now = int(time.time()) if now is None else now
        request.validate_operation()
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS provider_credentials (
                provider TEXT PRIMARY KEY, revision TEXT NOT NULL, encrypted BLOB,
                model TEXT, enabled INTEGER NOT NULL DEFAULT 0)""")
            db.execute("""CREATE TABLE IF NOT EXISTS provider_credential_audit (
                id INTEGER PRIMARY KEY, provider TEXT NOT NULL, action TEXT NOT NULL,
                created_at INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS gemini_validation (
                revision TEXT PRIMARY KEY, attempt TEXT NOT NULL, verified INTEGER NOT NULL)""")
            for provider in PROVIDERS:
                revision = secrets.token_hex(16)
                encrypted = (
                    self.seal(provider, revision, legacy_gemini)
                    if provider == "gemini" and legacy_gemini else None
                )
                inserted = db.execute(
                    """INSERT OR IGNORE INTO provider_credentials
                    (provider, revision, encrypted) VALUES (?, ?, ?)""",
                    (provider, revision, encrypted),
                )
                if encrypted is not None and inserted.rowcount:
                    db.execute(
                        "INSERT INTO provider_credential_audit(provider, action, created_at) VALUES (?, 'import', ?)",
                        (provider, now),
                    )
            from aegis.distributed.gemini_review import reviewed
            from aegis.models.registry import GEMINI_MODEL
            if request.action == "list":
                def state(provider, revision, model, enabled):
                    if provider != "gemini":
                        return {}
                    review = reviewed(self, revision)
                    validation = db.execute(
                        "SELECT verified FROM gemini_validation WHERE revision=?", (revision,)
                    ).fetchone()
                    verified = bool(validation and validation[0] == 1 and review and
                                    enabled and model == GEMINI_MODEL)
                    return {"reviewed": bool(review), "validated": verified,
                            "needs_validation": bool(validation and validation[0] == 0),
                            "recommended_model": GEMINI_MODEL}

                from aegis.models.openai_compatible import APPROVED_ROUTES

                return {"connections": [
                    {"provider": provider, "revision": revision, "configured": configured == 1,
                     "model": model, "enabled": enabled == 1,
                     **(info := state(provider, revision, model, enabled)),
                     "eligible": configured == 1 and enabled == 1 and (info.get("validated") or any(
                         route.provider == provider and route.model == model and route.credential_revision == revision
                         for route in APPROVED_ROUTES
                     ))}
                    for provider, revision, configured, model, enabled in db.execute(
                        "SELECT provider, revision, encrypted IS NOT NULL, model, enabled FROM provider_credentials"
                    )
                ]}

            provider = request.provider
            revision, encrypted = db.execute(
                "SELECT revision, encrypted FROM provider_credentials WHERE provider = ?", (provider,)
            ).fetchone()
            if revision != request.revision:
                raise GatewayDenied("Credential revision changed")
            if provider == "gemini" and request.action != "reveal":
                db.execute("DELETE FROM gemini_validation")
            if request.action == "validate":
                if not encrypted:
                    raise GatewayDenied("Missing credential")
                attempt = secrets.token_hex(16)
                db.execute("UPDATE provider_credentials SET model=?,enabled=0 WHERE provider='gemini'",
                           (GEMINI_MODEL,))
                db.execute("INSERT INTO gemini_validation VALUES (?,?,0)", (revision, attempt))
                result = {"attempt": attempt, "reviewed": bool(reviewed(self, revision))}
            elif request.action == "reveal":
                if not encrypted:
                    raise GatewayDenied("Credential unavailable")
                result = {"credential": self.open(provider, revision, encrypted)}
            elif request.action == "configure":
                if request.enabled and encrypted is None:
                    raise GatewayDenied("Credential unavailable")
                db.execute("UPDATE provider_credentials SET model = ?, enabled = ? WHERE provider = ?",
                           (request.model, request.enabled, provider))
                result = {"ok": True}
            else:
                revision = secrets.token_hex(16)
                encrypted = (
                    self.seal(provider, revision, request.credential.get_secret_value())
                    if request.action == "replace" else None
                )
                db.execute("""UPDATE provider_credentials SET revision = ?, encrypted = ?, model = ?, enabled = 0
                              WHERE provider = ?""", (revision, encrypted, GEMINI_MODEL if provider == "gemini" and encrypted else None, provider))
                result = {"ok": True}
            db.execute(
                "INSERT INTO provider_credential_audit(provider, action, created_at) VALUES (?, ?, ?)",
                (provider, request.action, now),
            )
            db.execute("DELETE FROM provider_credential_audit WHERE created_at < ?", (now - 90 * 86400,))
            return result

    def seal(self, provider, revision, value):
        nonce = secrets.token_bytes(12)
        aad = f"aegis-vault-v1:{provider}:{revision}".encode()
        return nonce + self.cipher.encrypt(nonce, value.encode(), aad)

    def reviewed_credential(self, attempt=None, *, activate=False, expected=None):
        """Never expose staged credentials through normal inference dispatch."""
        from aegis.distributed.gemini_review import reviewed
        from aegis.models.registry import GEMINI_MODEL

        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            if activate:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT c.revision,c.encrypted,v.attempt,v.verified,c.enabled
                FROM provider_credentials c JOIN gemini_validation v ON c.revision=v.revision
                WHERE c.provider='gemini' AND c.model=? AND c.encrypted IS NOT NULL""",
                (GEMINI_MODEL,)).fetchone()
            if (not row or (expected is not None and expected != row[0])
                    or not reviewed(self, row[0])):
                raise GatewayDenied("Review expired or credential changed")
            revision, encrypted, pending, verified, enabled = row
            if attempt is None:
                if not verified or not enabled or activate:
                    raise GatewayDenied("Validate the connection first")
            elif attempt != pending or verified or enabled:
                raise GatewayDenied("Validation attempt superseded")
            if activate:
                db.execute("UPDATE gemini_validation SET verified=1 WHERE revision=?", (revision,))
                db.execute("UPDATE provider_credentials SET enabled=1 WHERE revision=?", (revision,))
                return
            if expected is None:
                return revision, self.open("gemini", revision, encrypted)

    def dispatch_credential(self, provider, model, *, expected_revision=None):
        """Read a staged connection for dispatch without using the reveal RPC."""
        try:
            with closing(sqlite3.connect(self.path, timeout=2)) as db:
                row = db.execute(
                    """SELECT revision, encrypted FROM provider_credentials
                       WHERE provider = ? AND model = ? AND enabled = 1
                         AND encrypted IS NOT NULL""",
                    (provider, model),
                ).fetchone()
        except (sqlite3.Error, OSError):
            raise ProviderUnavailable("Credential storage unavailable") from None
        if row is None or (expected_revision is not None and row[0] != expected_revision):
            raise GatewayDenied("Dispatch credential changed or disabled")
        revision, encrypted = row
        if expected_revision is None:
            return revision, self.open(provider, revision, encrypted)

    def open(self, provider, revision, value):
        from cryptography.exceptions import InvalidTag

        aad = f"aegis-vault-v1:{provider}:{revision}".encode()
        try:
            return self.cipher.decrypt(value[:12], value[12:], aad).decode()
        except (InvalidTag, UnicodeError):
            raise ProviderUnavailable("Credential unavailable") from None


def signature(key, claims):
    return hmac.new(key, b"provider-vault-v1:" + canonical(claims), hashlib.sha256).hexdigest()


def manage(guard, envelope, get_vault, legacy_gemini):
    claims = envelope["claims"]
    now = int(time.time())
    if (
        set(envelope) != {"claims", "signature"}
        or set(claims) != {"issued", "expires", "nonce", "payload"}
        or type(claims["issued"]) is not int or type(claims["expires"]) is not int
        or not claims["issued"] <= now < claims["expires"] <= claims["issued"] + 15
        or not re.fullmatch(r"[0-9a-f]{32}", claims["nonce"])
        or not hmac.compare_digest(signature(guard.key, claims), envelope["signature"])
    ):
        raise GatewayDenied("Credential operation denied")
    operation = VaultRequest.model_validate(claims["payload"])
    confirm(guard.key, envelope)
    try:
        with closing(sqlite3.connect(guard.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM inference_replay WHERE expires <= ?", (now,))
            db.execute("INSERT INTO inference_replay VALUES (?, ?)", (claims["nonce"], claims["expires"]))
    except sqlite3.Error:
        raise GatewayDenied("Credential operation denied") from None
    return get_vault().execute(operation, legacy_gemini, now=now)


def remote_manage(operation, recheck):
    try:
        key = load_key(os.environ["AEGIS_INFERENCE_RPC_KEY_FILE"])
        tls = ssl.create_default_context(cafile=os.environ["AEGIS_INFERENCE_RPC_CA_FILE"])
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), RejectRedirects(), urllib.request.HTTPSHandler(context=tls)
        )
        payload = operation.model_dump(exclude_unset=True)
        if operation.credential is not None:
            payload["credential"] = operation.credential.get_secret_value()
        now = int(time.time())
        claims = dict(issued=now, expires=now + 15, nonce=secrets.token_hex(16), payload=payload)
        envelope = dict(claims=claims, signature=signature(key, claims))
        request = urllib.request.Request(
            URL.split("/internal/", 1)[0] + PATH, data=canonical(envelope),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with pending(key, envelope, recheck), opener.open(request, timeout=5) as reply:
            raw = reply.read(8193)
        if len(raw) > 8192:
            raise ValueError()
        result = json.loads(raw, object_pairs_hook=unique_fields)
        if type(result) is not dict:
            raise ValueError()
        return result
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 403:
            raise GatewayDenied("Credential operation denied") from None
        raise ProviderUnavailable("Credential management unavailable") from None
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError):
        raise ProviderUnavailable("Credential management unavailable") from None


def configured_vault():
    key_path = Path("/rpc-config/provider-vault.key")
    info = key_path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Provider vault key must be private")
    return ProviderVault(
        "/rpc-state/provider-vault.sqlite3",
        load_key(key_path),
    )
