"""Consent-bound fixture execution. No live provider or network capability."""
import hashlib, json, time
from authorization import Scope
from security import Denied
from orchestrator import Task, FIXTURES, Orchestrator, SyntheticGateway

class Gateway:
    def __init__(self, policy, stopped):
        self.policy = policy
        self.stopped = stopped
        self.orchestrator = Orchestrator(SyntheticGateway(stopped))

    @staticmethod
    def scope(task):
        if type(task) is not Task or task.intent not in FIXTURES or task.fixture != task.intent or type(task.output_budget) is not int or not 1 <= task.output_budget <= 256:
            raise Denied()
        payload = json.dumps([task.intent, FIXTURES[task.fixture], task.output_budget], separators=(',', ':')).encode()
        return Scope('ai.resume', 'ai-gateway', 'synthetic-v1', hashlib.sha256(payload).hexdigest())

    def execute(self, principal, task, grant, *, timeout=2):
        if type(timeout) not in (int, float) or not 0 < timeout <= 20:
            raise Denied()
        deadline = time.monotonic() + timeout
        scope = self.scope(task)
        if self.stopped(): raise Denied()
        self.policy.consume(principal, scope, grant)
        remaining = deadline - time.monotonic()
        if remaining <= 0 or self.stopped(): raise Denied()
        result = self.orchestrator.run(task, timeout=remaining)
        if self.stopped() or time.monotonic() >= deadline: raise Denied()
        self.policy.check(principal, scope)
        return {**result, 'usage': None, 'mode': 'synthetic'}
