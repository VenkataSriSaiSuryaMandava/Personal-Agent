"""Isolated A2 authentication primitives; no user or business authorization."""
from contextlib import contextmanager
import hashlib, hmac, json, re, sqlite3, time, secrets

class Denied(Exception): pass

@contextmanager
def connection(path, **kwargs):
    db = sqlite3.connect(path, **kwargs)
    try:
        with db:
            yield db
    finally:
        db.close()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()

def issue(key, issuer, audience, now=None):
    now = int(time.time()) if now is None else now
    claims = dict(issuer=issuer, audience=audience, operation='security.probe', issued=now, expires=now+30, nonce=secrets.token_hex(16), digest=hashlib.sha256(b'{}').hexdigest())
    return dict(claims=claims, signature=hmac.new(key, canonical(claims), hashlib.sha256).hexdigest())

class Guard:
    def __init__(self, audience, keys, database, stopped):
        self.audience, self.keys, self.database, self.stopped = audience, keys, database, stopped
        with connection(database) as db:
            db.execute('CREATE TABLE IF NOT EXISTS replay (issuer TEXT, nonce TEXT, expires INTEGER, PRIMARY KEY(issuer,nonce))')
    def verify(self, envelope, now=None):
        now = int(time.time()) if now is None else now
        try:
            if self.stopped() or set(envelope) != {'claims','signature'}: raise Denied()
            c = envelope['claims']; sig = envelope['signature']
            if set(c) != {'issuer','audience','operation','issued','expires','nonce','digest'}: raise Denied()
            key = self.keys.get(c['issuer'])
            if not isinstance(key, bytes) or len(key)<32: raise Denied()
            if not isinstance(sig,str) or not hmac.compare_digest(sig,hmac.new(key,canonical(c),hashlib.sha256).hexdigest()): raise Denied()
            if c['audience'] != self.audience or c['operation'] != 'security.probe' or c['digest'] != hashlib.sha256(b'{}').hexdigest(): raise Denied()
            if type(c['issued']) is not int or type(c['expires']) is not int or not c['issued'] <= now < c['expires'] <= c['issued']+30: raise Denied()
            if not isinstance(c['nonce'],str) or not re.fullmatch('[0-9a-f]{32}',c['nonce']): raise Denied()
            with connection(self.database, timeout=2) as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('DELETE FROM replay WHERE expires <= ?', (now,))
                db.execute('INSERT INTO replay VALUES (?,?,?)',(c['issuer'],c['nonce'],c['expires']))
                if self.stopped(): raise Denied()
        except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OverflowError): raise Denied() from None
        return {'status':'authenticated','operation':'security.probe'}
