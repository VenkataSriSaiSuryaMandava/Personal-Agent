import unittest,tempfile,pathlib,concurrent.futures,dataclasses
from authorization import Policy,Principal,Scope,Denied
class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.path=pathlib.Path(t.name)/'policy'; self.active=True; self.stop=False
        self.p=Principal('owner','session','owner'); self.s=Scope('ai.resume','ai-gateway','r1','a'*64); self.policy=Policy(self.path,lambda p:self.active,lambda:self.stop)
    def grant(self): return self.policy.grant(self.p,self.s,'consent',confirmed=True)
    def test_guest(self):
        with self.assertRaises(Denied): self.policy.grant(dataclasses.replace(self.p,role='guest'),self.s,'consent',confirmed=True)
    def test_confirmation(self):
        with self.assertRaises(Denied): self.policy.grant(self.p,self.s,'consent')
    def test_kind(self):
        with self.assertRaises(Denied): self.policy.grant(self.p,self.s,'approval',confirmed=True)
    def test_binding(self):
        t=self.grant()
        for p,s in [(dataclasses.replace(self.p,session='other'),self.s),(self.p,dataclasses.replace(self.s,digest='b'*64)),(self.p,dataclasses.replace(self.s,revision='r2'))]:
            with self.assertRaises(Denied): self.policy.consume(p,s,t)
        self.assertTrue(self.policy.consume(self.p,self.s,t))
    def test_restart(self):
        t=self.grant(); self.policy.consume(self.p,self.s,t)
        with self.assertRaises(Denied): Policy(self.path,lambda p:True,lambda:False).consume(self.p,self.s,t)
    def test_stop(self):
        t=self.grant(); self.stop=True
        with self.assertRaises(Denied): self.policy.consume(self.p,self.s,t)
    def test_revoked(self):
        t=self.grant(); self.active=False
        with self.assertRaises(Denied): self.policy.consume(self.p,self.s,t)
    def test_expiry(self):
        t=self.grant()
        with self.policy.connect() as db: db.execute('UPDATE grants SET expires=0')
        with self.assertRaises(Denied): self.policy.consume(self.p,self.s,t)
    def test_concurrent(self):
        t=self.grant()
        def run(i):
            try: return self.policy.consume(self.p,self.s,t)
            except Denied: return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: self.assertEqual(sum(pool.map(run,range(16))),1)
    def test_external(self):
        s=Scope('communication.send','communication','r1','b'*64); t=self.policy.grant(self.p,s,'approval',confirmed=True); self.assertTrue(self.policy.consume(self.p,s,t))
    def test_unknown(self):
        with self.assertRaises(Denied): self.policy.grant(self.p,dataclasses.replace(self.s,action='unknown'),'consent',confirmed=True)
    def test_audit(self):
        t=self.grant(); self.policy.consume(self.p,self.s,t)
        with self.policy.connect() as db: self.assertEqual(db.execute('SELECT event FROM audit ORDER BY id').fetchall(),[('granted',),('consumed',)])
if __name__=='__main__': unittest.main()
