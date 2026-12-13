import unittest, tempfile, pathlib, secrets, concurrent.futures
from security import Guard, issue, Denied
class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=pathlib.Path(self.tmp.name)/'replay.sqlite'; self.key=secrets.token_bytes(32); self.stop=False
        self.guard=Guard('career',{'orchestrator':self.key},self.path,lambda:self.stop)
    def token(self): return issue(self.key,'orchestrator','career',100)
    def test_valid_replay_restart(self):
        t=self.token(); self.guard.verify(t,101)
        with self.assertRaises(Denied): Guard('career',{'orchestrator':self.key},self.path,lambda:False).verify(t,101)
    def test_expiry(self):
        for now in (99,130):
            with self.assertRaises(Denied): self.guard.verify(self.token(),now)
    def test_wrong_audience(self):
        with self.assertRaises(Denied): self.guard.verify(issue(self.key,'orchestrator','context',100),101)
    def test_wrong_key(self):
        with self.assertRaises(Denied): self.guard.verify(issue(secrets.token_bytes(32),'orchestrator','career',100),101)
    def test_unknown_issuer(self):
        with self.assertRaises(Denied): self.guard.verify(issue(self.key,'guest','career',100),101)
    def test_tampering(self):
        t=self.token(); t['claims']['operation']='execute'
        with self.assertRaises(Denied): self.guard.verify(t,101)
    def test_stop(self):
        self.stop=True
        with self.assertRaises(Denied): self.guard.verify(self.token(),101)
    def test_malformed(self):
        for t in (None,[],{}, {'claims':None,'signature':'x'}):
            with self.assertRaises(Denied): self.guard.verify(t,101)
    def test_concurrent(self):
        t=self.token()
        def attempt(_):
            try: self.guard.verify(t,101); return 1
            except Denied: return 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: self.assertEqual(sum(pool.map(attempt,range(16))),1)
if __name__=='__main__': unittest.main()
