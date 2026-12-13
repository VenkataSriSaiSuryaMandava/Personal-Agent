"""Authenticated synthetic task endpoint; no live provider or Owner adapter."""
import hashlib, hmac, json, secrets, time, sqlite3, re
from contextlib import closing
from security import canonical, Denied
from authorization import Principal
from orchestrator import Task, Rejected
from transport import handler

OP = 'synthetic.task'
def issue_task(key, issuer, audience, payload):
    now = int(time.time())
    claims = dict(issuer=issuer,audience=audience,operation=OP,issued=now,expires=now+30,nonce=secrets.token_hex(16),digest=hashlib.sha256(canonical(payload)).hexdigest())
    return dict(claims=claims,signature=hmac.new(key,canonical(claims),hashlib.sha256).hexdigest(),payload=payload)

class TaskEndpoint:
    def __init__(self, guard, gateway, principal_lookup):
        self.guard, self.gateway, self.principal_lookup = guard,gateway,principal_lookup
    def execute(self, envelope):
        g=self.guard
        try:
            if g.stopped() or set(envelope)!={'claims','signature','payload'}: raise Denied()
            c,p,s=envelope['claims'],envelope['payload'],envelope['signature']
            if set(c)!={'issuer','audience','operation','issued','expires','nonce','digest'} or c['issuer']!='orchestrator' or c['audience']!=g.audience or g.audience!='ai-gateway' or c['operation']!=OP: raise Denied()
            key=g.keys.get(c['issuer']); now=int(time.time())
            if not isinstance(key,bytes) or len(key)<32 or not isinstance(s,str) or not hmac.compare_digest(s,hmac.new(key,canonical(c),hashlib.sha256).hexdigest()): raise Denied()
            if c['digest']!=hashlib.sha256(canonical(p)).hexdigest() or type(c['issued']) is not int or type(c['expires']) is not int or not c['issued']<=now<c['expires']<=c['issued']+30 or not re.fullmatch('[0-9a-f]{32}',c['nonce']): raise Denied()
            if set(p)!={'session','grant','intent','fixture','output_budget'} or not all(type(p[k]) is str and 0<len(p[k])<=256 for k in ('session','grant','intent','fixture')): raise Denied()
            with closing(sqlite3.connect(g.database,timeout=2)) as db, db:
                db.execute('BEGIN IMMEDIATE'); db.execute('DELETE FROM replay WHERE expires<=?',(now,)); db.execute('INSERT INTO replay VALUES (?,?,?)',(c['issuer'],c['nonce'],c['expires']))
                if g.stopped(): raise Denied()
            principal=self.principal_lookup(p['session'])
            if type(principal) is not Principal or principal.session != p['session']: raise Denied()
            return self.gateway.execute(principal,Task(p['intent'],p['fixture'],p['output_budget']),p['grant'])
        except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OverflowError,Rejected): raise Denied() from None

def task_handler(name, guard, endpoint):
    base=handler(name,guard)
    class Handler(base):
        def do_POST(self):
            if self.path!='/internal/v1/synthetic/task': return super().do_POST()
            try:
                if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1: raise Denied()
                size=int(self.headers['Content-Length'])
                if not 0<size<=4096 or self.headers.get_content_type()!='application/json': raise Denied()
                def unique(pairs):
                    result={}
                    for k,v in pairs:
                        if k in result: raise Denied()
                        result[k]=v
                    return result
                result=endpoint.execute(json.loads(self.rfile.read(size),object_pairs_hook=unique))
            except (Denied,ValueError,TypeError,OSError,RecursionError): return self.reply(403,{'error':'denied'})
            self.reply(200,result)
    return Handler
