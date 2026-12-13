import unittest, tempfile
from pathlib import Path
from security import Guard, Denied
from authorization import Policy, Principal
from gateway import Gateway
from orchestrator import Task
from task_transport import TaskEndpoint, issue_task
class TaskTransportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); root=Path(tmp.name)
        self.stop=False; self.key=b'x'*32; self.p=Principal('fixture','session','owner')
        policy=Policy(root/'policy',lambda p:p==self.p,lambda:self.stop)
        gateway=Gateway(policy,lambda:self.stop)
        self.guard=Guard('ai-gateway',{'orchestrator':self.key},root/'replay',lambda:self.stop)
        self.endpoint=TaskEndpoint(self.guard,gateway,lambda s:self.p if s=='session' else None)
        self.payload=dict(session='session',grant=policy.grant(self.p,gateway.scope(Task('summary','summary')),'consent',confirmed=True),intent='summary',fixture='summary',output_budget=128)
    def envelope(self): return issue_task(self.key,'orchestrator','ai-gateway',self.payload.copy())
    def test_success_replay(self):
        e=self.envelope(); self.assertEqual(self.endpoint.execute(e)['provider_calls'],0)
        with self.assertRaises(Denied): self.endpoint.execute(e)
    def test_tamper(self):
        e=self.envelope(); e['payload']['output_budget']=64
        with self.assertRaises(Denied): self.endpoint.execute(e)
    def test_wrong_key(self):
        with self.assertRaises(Denied): self.endpoint.execute(issue_task(b'z'*32,'orchestrator','ai-gateway',self.payload))
    def test_wrong_audience(self):
        with self.assertRaises(Denied): self.endpoint.execute(issue_task(self.key,'orchestrator','career',self.payload))
    def test_wrong_session(self):
        self.payload['session']='other'
        with self.assertRaises(Denied): self.endpoint.execute(self.envelope())
    def test_stop(self):
        self.stop=True
        with self.assertRaises(Denied): self.endpoint.execute(self.envelope())
    def test_consent_reuse(self):
        self.endpoint.execute(self.envelope())
        with self.assertRaises(Denied): self.endpoint.execute(self.envelope())
