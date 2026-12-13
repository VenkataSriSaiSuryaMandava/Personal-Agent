"""Synthetic-only execution boundary; no live provider or private input adapter."""
from dataclasses import dataclass
from time import monotonic
from threading import Lock
from typing import Literal

class Rejected(Exception): pass

@dataclass(frozen=True)
class Task:
    intent: str
    fixture: str
    output_budget: int = 128

FIXTURES = {'summary': 'Synthetic job description.', 'match': 'Synthetic skills and job requirements.'}
ROUTES = {'summary': 'ai-gateway', 'match': 'career'}

class SyntheticGateway:
    def __init__(self, stopped, quota=1024):
        self.stopped = stopped
        self.remaining = quota
        self.lock = Lock()
    def execute(self, task, deadline):
        if type(task) is not Task or type(task.intent) is not str or type(task.fixture) is not str or task.intent not in ROUTES or task.fixture != task.intent or type(task.output_budget) is not int or not 1 <= task.output_budget <= 256:
            raise Rejected('invalid task')
        # Byte-based conservative synthetic budget, not provider token measurement.
        reserve = len(FIXTURES[task.fixture].encode()) + task.output_budget
        with self.lock:
            if self.stopped() or monotonic() >= deadline or reserve > self.remaining:
                raise Rejected('execution blocked')
            self.remaining -= reserve
        result = {'status': 'synthetic', 'text': 'Fixture processed.'}
        if self.stopped() or monotonic() >= deadline or len(result['text'].encode()) > task.output_budget:
            raise Rejected('result blocked')
        return result, reserve

class Orchestrator:
    def __init__(self, gateway): self.gateway = gateway
    def run(self, task, *, timeout=2):
        if type(timeout) not in (int,float) or not 0 < timeout <= 20: raise Rejected('invalid deadline')
        result, reserved = self.gateway.execute(task, monotonic()+timeout)
        if type(result) is not dict or set(result) != {'status','text'} or result['status'] != 'synthetic' or type(result['text']) is not str or len(result['text'].encode()) > task.output_budget:
            raise Rejected('invalid response')
        return {'route': ROUTES[task.intent], 'result': result, 'reserved_bytes': reserved, 'provider_calls': 0}
