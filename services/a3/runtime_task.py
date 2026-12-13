"""Synthetic-only HTTPS runtime. Never accepts real Owner sessions or provider calls."""
import ssl, sys, json
from pathlib import Path
from http.server import ThreadingHTTPServer
from security import Guard
from authorization import Policy, Principal
from gateway import Gateway
from orchestrator import Task
from task_transport import TaskEndpoint, task_handler, issue_task
from runtime_probe import request

def components(config, state):
    principal=Principal('fixture-owner','fixture-session','owner')
    stopped=lambda: not (config/'enabled').is_file()
    policy=Policy(state/'policy.sqlite',lambda p:p==principal and not stopped(),stopped)
    return principal,policy,Gateway(policy,stopped),stopped

def serve(config,state):
    p,policy,gateway,stopped=components(config,state)
    key=bytes.fromhex((config/'orchestrator.key').read_text().strip())
    guard=Guard('ai-gateway',{'orchestrator':key},state/'replay.sqlite',stopped)
    endpoint=TaskEndpoint(guard,gateway,lambda s:p if s==p.session else None)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.minimum_version=ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(config/'server.crt',config/'server.pem')
    with ThreadingHTTPServer(('0.0.0.0',8443),task_handler('ai-gateway',guard,endpoint)) as server:
        server.socket=tls.wrap_socket(server.socket,server_side=True); server.serve_forever()

def grant(config,state):
    p,policy,gateway,_=components(config,state)
    print(policy.grant(p,gateway.scope(Task('summary','summary',128)),'consent',confirmed=True))

def probe(config,token):
    key=bytes.fromhex((config/'outgoing'/'ai-gateway').read_text().strip())
    payload=dict(session='fixture-session',grant=token,intent='summary',fixture='summary',output_budget=128)
    path='/internal/v1/synthetic/task'
    def envelope(): return issue_task(key,'orchestrator','ai-gateway',payload.copy())
    bad=envelope(); bad['payload']['output_budget']=64
    request('ai-gateway',path,bad,403)
    e=envelope(); result=request('ai-gateway',path,e)
    if result.get('provider_calls')!=0 or result.get('mode')!='synthetic' or result.get('usage') is not None: raise RuntimeError('Unexpected result')
    request('ai-gateway',path,e,403); request('ai-gateway',path,envelope(),403)
    print('HTTPS task execution, tampering, replay and consent reuse validated')

if __name__=='__main__':
    config=Path('/config'); state=Path('/state')
    if sys.argv[1]=='serve': serve(config,state)
    elif sys.argv[1]=='grant': grant(config,state)
    elif sys.argv[1]=='probe': probe(config,sys.stdin.read().strip())
    else: raise SystemExit('Unknown command')
