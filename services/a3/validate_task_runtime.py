"""Ephemeral six-service Docker validation; no production mounts or ports."""
import pathlib, tempfile, subprocess, secrets, json, time, sys, os
NAMES=['api-gateway','orchestrator','ai-gateway','context','skill-tool','career']
ROOT=pathlib.Path(__file__).resolve().parent
def run(args,**kw): return subprocess.run(args,check=True,**kw)
def main():
    run(['docker','info'],stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory(prefix='aegis-a34-') as temp:
        p=pathlib.Path(temp); project='aegis-a34-'+secrets.token_hex(5)
        def openssl(*args): run(['openssl',*map(str,args)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        openssl('req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=Aegis ephemeral test CA','-keyout',p/'ca.pem','-out',p/'ca.crt')
        services={}
        for i,name in enumerate(NAMES):
            config=p/name; config.mkdir(); (config/'outgoing').mkdir(); (config/'enabled').touch()
            (config/'ca.crt').write_bytes((p/'ca.crt').read_bytes())
            openssl('req','-new','-newkey','rsa:2048','-nodes','-subj','/CN='+name,'-keyout',config/'server.pem','-out',p/'request.csr')
            (p/'ext').write_text('subjectAltName=DNS:'+name+'\nextendedKeyUsage=serverAuth\n')
            openssl('x509','-req','-in',p/'request.csr','-CA',p/'ca.crt','-CAkey',p/'ca.pem','-set_serial',str(i+1),'-days','1','-extfile',p/'ext','-out',config/'server.crt')
            services[name]={'build':{'context':str(ROOT),'dockerfile':'Dockerfile.task'},'environment':{'AEGIS_SERVICE':name},'volumes':[str(config)+':/config:ro'],'tmpfs':['/state:uid=10001,gid=10001,mode=0700'],'networks':['isolated'],'read_only':True,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true'],'mem_limit':'96m','pids_limit':32}
        for i,issuer in enumerate(NAMES):
            target=NAMES[(i+1)%len(NAMES)]; key=secrets.token_hex(32)
            (p/issuer/'outgoing'/target).write_text(key); (p/target/(issuer+'.key')).write_text(key)
        # Host temp parent is private; mounted synthetic files must be readable by container UID.
        for name in NAMES:
            for f in (p/name).rglob('*'):
                if f.is_file(): f.chmod(0o644)
        services['ai-gateway']['command']=['python','/app/runtime_task.py','serve']
        compose=p/'compose.json'; compose.write_text(json.dumps({'services':services,'networks':{'isolated':{'internal':True}}}))
        cmd=['docker','compose','-p',project,'-f',str(compose)]
        run(cmd+['config','--quiet'])
        try:
            run(cmd+['up','-d','--build'])
            for i,issuer in enumerate(NAMES):
                target=NAMES[(i+1)%len(NAMES)]
                # Wait for TLS health only, never retry a consumed signed request.
                for attempt in range(30):
                    check=subprocess.run(cmd+['exec','-T',issuer,'python','-c',f'import runtime_probe as r; r.request({target!r},"/health")'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    if check.returncode==0: break
                    time.sleep(1)
                else: raise RuntimeError('TLS readiness failed: '+target)
                run(cmd+['exec','-T',issuer,'python','/app/runtime_probe.py',target,issuer])
            token=subprocess.check_output(cmd+['exec','-T','ai-gateway','python','/app/runtime_task.py','grant'],text=True).strip()
            run(cmd+['exec','-T','orchestrator','python','/app/runtime_task.py','probe'],input=token,text=True)
            print('Six-service synthetic task runtime validation passed')
        finally:
            run(cmd+['down','--remove-orphans'])
if __name__=='__main__': main()
