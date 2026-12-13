import unittest
from orchestrator import Task, SyntheticGateway, Orchestrator, Rejected
from time import monotonic
class Tests(unittest.TestCase):
    def setUp(self):
        self.stop=False
        self.g= SyntheticGateway(lambda:self.stop)
        self.o=Orchestrator(self.g)
    def test_routes(self):
        for intent,route in [('summary','ai-gateway'),('match','career')]:
            r=self.o.run(Task(intent,intent)); self.assertEqual(r['route'],route); self.assertEqual(r['provider_calls'],0)
    def test_private(self):
        with self.assertRaises(Rejected): self.o.run(Task('summary','private resume'))
    def test_unknown(self):
        with self.assertRaises(Rejected): self.o.run(Task('send','send'))
    def test_stop(self):
        self.stop=True
        with self.assertRaises(Rejected): self.o.run(Task('summary','summary'))
    def test_quota(self):
        self.g.remaining=0
        with self.assertRaises(Rejected): self.o.run(Task('summary','summary'))
    def test_deadline(self):
        with self.assertRaises(Rejected): self.g.execute(Task('summary','summary'),monotonic()-1)
    def test_budget(self):
        for budget in (True,0,257,1):
            with self.assertRaises(Rejected): self.o.run(Task('summary','summary',budget))
    def test_bad_response(self):
        self.g.execute=lambda *a: ({'status':'live','text':'x'},1)
        with self.assertRaises(Rejected): self.o.run(Task('summary','summary'))
