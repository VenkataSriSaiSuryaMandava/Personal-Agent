"""Local policy boundary. Only trusted identity adapters may construct Principal.
No network endpoint or external execution is enabled by this module.
"""
import sqlite3, time, secrets, re
from dataclasses import dataclass
from security import Denied, connection
@dataclass(frozen=True)
class Principal:
    owner: str
    session: str
    role: str
@dataclass(frozen=True)
class Scope:
    action: str
    destination: str
    revision: str
    digest: str
RULES={('ai.resume','ai-gateway'):'consent',('communication.send','communication'):'approval'}
class Policy:
    def __init__(self,path,active,stopped):
        self.path,self.active,self.stopped=path,active,stopped
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS grants (id TEXT PRIMARY KEY, owner TEXT, session TEXT, action TEXT, destination TEXT, revision TEXT, digest TEXT, kind TEXT, expires INTEGER, used INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, ts INTEGER, event TEXT, action TEXT, grant_id TEXT)')
    def connect(self): return connection(self.path,timeout=5)
    def check(self,p,s):
        if not isinstance(p,Principal) or p.role!='owner' or not p.owner or not p.session or self.stopped() or not self.active(p): raise Denied()
        if not isinstance(s,Scope) or (s.action,s.destination) not in RULES or not isinstance(s.revision,str) or not 0<len(s.revision)<=128 or not isinstance(s.digest,str) or not re.fullmatch('[0-9a-f]{64}',s.digest): raise Denied()
        return RULES[s.action,s.destination]
    def grant(self,p,s,kind,*,confirmed=False):
        if confirmed is not True or self.check(p,s)!=kind: raise Denied()
        token=secrets.token_hex(32); now=int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE'); self.check(p,s)
            db.execute('INSERT INTO grants VALUES (?,?,?,?,?,?,?,?,?,0)',(token,p.owner,p.session,s.action,s.destination,s.revision,s.digest,kind,now+120))
            db.execute('INSERT INTO audit(ts,event,action,grant_id) VALUES (?,?,?,?)',(now,'granted',s.action,token[:12]))
        return token
    def consume(self,p,s,token):
        try:
            kind=self.check(p,s)
            if not isinstance(token,str) or not re.fullmatch('[0-9a-f]{64}',token): raise Denied()
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE'); self.check(p,s); now=int(time.time())
                cur=db.execute('UPDATE grants SET used=1 WHERE id=? AND owner=? AND session=? AND action=? AND destination=? AND revision=? AND digest=? AND kind=? AND expires>? AND used=0',(token,p.owner,p.session,s.action,s.destination,s.revision,s.digest,kind,now))
                if cur.rowcount!=1: raise Denied()
                db.execute('INSERT INTO audit(ts,event,action,grant_id) VALUES (?,?,?,?)',(now,'consumed',s.action,token[:12]))
            return True
        except (Denied,sqlite3.Error):
            try:
                with self.connect() as db: db.execute('INSERT INTO audit(ts,event) VALUES (?,?)',(int(time.time()),'denied'))
            except sqlite3.Error: pass
            raise Denied() from None
