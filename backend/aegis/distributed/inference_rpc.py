"""Narrow authenticated RPC for trusted, server-defined inference prompts only."""
import hashlib
import hmac
import json
import os
import re
import secrets
import ssl
import sqlite3
import time
import urllib.error
import urllib.request
from contextlib import closing
from aegis.distributed.dispatch import pending
from pathlib import Path

from aegis.models.gemini import RejectRedirects, unique_fields
from aegis.models.registry import resolve_model
from aegis.security.gateway import GatewayDenied, ProviderUnavailable
from aegis.security.prompts import PromptId
from aegis.security.rate_limit import RateLimitExceeded, UsageStorageUnavailable, reserve_usage

PATH = '/internal/v1/inference'
URL = 'https://ai-gateway:8443' + PATH
OP = 'trusted.inference.v1'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def load_key(path):
    key = bytes.fromhex(Path(path).read_text().strip())
    if len(key) != 32:
        raise ValueError('Invalid RPC key')
    return key


def issue(key, prompt_id, model, now=None):
    now = int(time.time()) if now is None else now
    claims = dict(issuer='owner-backend', audience='ai-gateway', operation=OP,
                  issued=now, expires=now+30, nonce=secrets.token_hex(16),
                  prompt_id=PromptId(prompt_id).value, model=model)
    return dict(claims=claims, signature=hmac.new(key, canonical(claims), hashlib.sha256).hexdigest())


class ReplayGuard:
    def __init__(self, key, path):
        if len(key) != 32:
            raise ValueError('Invalid RPC key')
        self.key, self.path = key, path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS inference_replay (nonce TEXT PRIMARY KEY, expires INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS api_usage (id INTEGER PRIMARY KEY, provider TEXT NOT NULL, created_at INTEGER NOT NULL)')

            db.execute("""CREATE TABLE IF NOT EXISTS dispatch_usage (
                nonce TEXT PRIMARY KEY, created_at INTEGER NOT NULL, model TEXT NOT NULL,
                status TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
                total_tokens INTEGER, elapsed_ms INTEGER)""")

    def recover_interrupted(self):
        """At exclusive startup, preserve quota and never replay a lost response."""
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("UPDATE dispatch_usage SET status='uncertain' WHERE status='pending'")

    def finish(self, nonce, status, usage, elapsed):
        if (
            status not in {"completed", "denied", "uncertain"}
            or type(usage) is not dict
            or type(elapsed) is not int
            or elapsed < 0
            or elapsed > 9223372036854775807
        ):
            raise UsageStorageUnavailable("Invalid accounting result")

        for field in (
            "input_tokens", "output_tokens", "total_tokens",
        ):
            value = usage.get(field)

            if value is not None and (
                type(value) is not int
                or not 0 <= value <= 9223372036854775807
            ):
                raise UsageStorageUnavailable("Invalid accounting result")

        try:
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                cursor = db.execute("""UPDATE dispatch_usage SET status=?, input_tokens=?, output_tokens=?,
                    total_tokens=?, elapsed_ms=? WHERE nonce=? AND status='pending'""",
                    (status, usage.get("input_tokens"), usage.get("output_tokens"),
                     usage.get("total_tokens"), elapsed, nonce))

                if cursor.rowcount != 1:
                    raise UsageStorageUnavailable(
                        "Pending accounting record unavailable"
                    )

        except (sqlite3.Error, OSError, OverflowError):
            raise UsageStorageUnavailable("Accounting unavailable") from None

    def reserve(self, claims):
        # Independent hard cap; never share the backend's private database.
        try:
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                now = int(time.time())
                reserve_usage(db, now)
                db.execute("DELETE FROM dispatch_usage WHERE created_at < ?", (now - 30*86400,))
                db.execute("""INSERT INTO dispatch_usage(nonce,created_at,model,status)
                    VALUES (?,?,?,'pending')""", (claims['nonce'], now, claims['model']))
        except (sqlite3.Error, OSError):
            raise UsageStorageUnavailable('Inference service usage storage unavailable') from None

    def verify_dynamic(self, envelope, now=None):
        from aegis.distributed.inference_contract import verify

        now = int(time.time()) if now is None else now
        claims, payload = verify(
            self.key, envelope, now=now,
        )

        try:
            with closing(sqlite3.connect(
                self.path, timeout=2,
            )) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "DELETE FROM inference_replay WHERE expires <= ?",
                    (now,),
                )
                db.execute(
                    "INSERT INTO inference_replay VALUES (?,?)",
                    (claims["nonce"], claims["expires"]),
                )

        except (sqlite3.Error, OSError):
            raise GatewayDenied(
                "Inference replay denied"
            ) from None

        return claims, payload

    def verify(self, envelope, now=None):
        now = int(time.time()) if now is None else now
        try:
            if set(envelope) != {'claims', 'signature'}:
                raise ValueError()
            c, sig = envelope['claims'], envelope['signature']
            if set(c) != {'issuer','audience','operation','issued','expires','nonce','prompt_id','model'}:
                raise ValueError()
            expected = hmac.new(self.key, canonical(c), hashlib.sha256).hexdigest()
            if not isinstance(sig,str) or not hmac.compare_digest(sig, expected):
                raise ValueError()
            if (c['issuer'],c['audience'],c['operation']) != ('owner-backend','ai-gateway',OP):
                raise ValueError()
            if type(c['issued']) is not int or type(c['expires']) is not int or not c['issued'] <= now < c['expires'] <= c['issued']+30:
                raise ValueError()
            if not re.fullmatch('[0-9a-f]{32}', c['nonce']):
                raise ValueError()
            prompt, model = PromptId(c['prompt_id']), resolve_model(requested_model=c['model'])
            if type(c['model']) is not str or model != c['model']:
                raise ValueError()
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('DELETE FROM inference_replay WHERE expires <= ?', (now,))
                db.execute('INSERT INTO inference_replay VALUES (?,?)', (c['nonce'],c['expires']))
            return prompt, model
        except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, RecursionError, OverflowError, GatewayDenied):
            raise GatewayDenied('Inference RPC denied') from None


def remote_inference(prompt_id, model, *, recheck):
    """No fallback or retry: an uncertain result may already have incurred usage."""
    try:
        key = load_key(os.environ['AEGIS_INFERENCE_RPC_KEY_FILE'])
        tls = ssl.create_default_context(cafile=os.environ['AEGIS_INFERENCE_RPC_CA_FILE'])
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), RejectRedirects(), urllib.request.HTTPSHandler(context=tls))
        envelope = issue(key, prompt_id, model)
        request = urllib.request.Request(URL, data=canonical(envelope),
                                         headers={'Content-Type':'application/json'}, method='POST')
        grant = pending(key, envelope, recheck)
        with grant, opener.open(request, timeout=25) as response:
            raw = response.read(100001)
        if len(raw)>100000:
            raise ValueError()
        result = json.loads(raw, object_pairs_hook=unique_fields)
        if set(result) != {'model','message'} or result['model'] != model or not isinstance(result['message'],str) or not result['message'].strip() or len(result['message'])>20000:
            raise ValueError()
        return result['message']
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        if status == 403:
            raise GatewayDenied('Inference RPC denied') from None
        if status == 429:
            raise RateLimitExceeded('Inference service quota exceeded') from None
        raise ProviderUnavailable('Inference service unavailable') from None
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError, AttributeError):
        raise ProviderUnavailable('Inference service unavailable') from None
