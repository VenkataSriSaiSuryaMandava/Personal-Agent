import json, ssl, urllib.request, urllib.error, sys
from pathlib import Path
from security import issue

def request(target, path, envelope=None, expected=200):
    ctx=ssl.create_default_context(cafile='/config/ca.crt')
    data=None if envelope is None else json.dumps(envelope).encode()
    req=urllib.request.Request('https://'+target+':8443'+path,data=data,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,context=ctx,timeout=5) as response:
            status=response.status; body=json.load(response)
    except urllib.error.HTTPError as error:
        with error: status=error.code; body=json.load(error)
    if status!=expected: raise RuntimeError(f'{target} {path}: {status} != {expected}')
    return body

if __name__=='__main__':
    target=sys.argv[1]; issuer=sys.argv[2]
    key=bytes.fromhex(Path('/config/outgoing/'+target).read_text().strip())
    assert request(target,'/health')['service']==target
    request(target,'/ready',expected=503)
    envelope=issue(key,issuer,target)
    assert request(target,'/internal/v1/security/probe',envelope)['status']=='authenticated'
    request(target,'/internal/v1/security/probe',envelope,403)
    request(target,'/internal/v1/security/probe',issue(key,issuer,'wrong'),403)
    request(target,'/internal/v1/security/probe',issue(b'x'*32,issuer,target),403)
    request(target,'/execute',issue(key,issuer,target),403)
    print(issuer+' -> '+target+': TLS, identity, replay, audience, signature, execution denial passed')
