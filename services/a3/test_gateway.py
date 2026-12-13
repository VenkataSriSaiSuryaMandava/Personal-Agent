import unittest, tempfile
from pathlib import Path
from authorization import Policy, Principal
from security import Denied
from orchestrator import Task
from gateway import Gateway

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.active = True; self.stop = False
        self.p = Principal('fixture-owner','fixture-session','owner')
        self.policy = Policy(Path(self.tmp.name)/'policy.sqlite', lambda p:self.active and p == self.p, lambda:self.stop)
        self.g = Gateway(self.policy, lambda:self.stop)
        self.task = Task('summary','summary')
    def grant(self): return self.policy.grant(self.p,self.g.scope(self.task),'consent',confirmed=True)
    def test_execution(self):
        token=self.grant(); result=self.g.execute(self.p,self.task,token)
        self.assertEqual(result['provider_calls'],0); self.assertIsNone(result['usage'])
        with self.assertRaises(Denied): self.g.execute(self.p,self.task,token)
    def test_guest(self):
        with self.assertRaises(Denied): self.g.execute(Principal('fixture-owner','fixture-session','guest'),self.task,self.grant())
    def test_changed_payload(self):
        with self.assertRaises(Denied): self.g.execute(self.p,Task('summary','summary',64),self.grant())
    def test_revoked(self):
        token=self.grant(); self.active=False
        with self.assertRaises(Denied): self.g.execute(self.p,self.task,token)
    def test_stop(self):
        token=self.grant(); self.stop=True
        with self.assertRaises(Denied): self.g.execute(self.p,self.task,token)
    def test_private(self):
        with self.assertRaises(Denied): self.g.execute(self.p,Task('summary','private'),self.grant())
    def test_timeout(self):
        with self.assertRaises(Denied): self.g.execute(self.p,self.task,self.grant(),timeout=0)
