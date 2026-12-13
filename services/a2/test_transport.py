import unittest, tempfile, threading, ssl, subprocess, pathlib, urllib.request, urllib.error, json, secrets
from transport import handler, ThreadingHTTPServer
from security import Guard, issue
class TransportTest(unittest.TestCase):
    def test_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp); key=secrets.token_bytes(32); stop=[False]
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',str(p/'key'),'-out',str(p/'cert')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            guard=Guard('career',{'orchestrator':key},p/'replay',lambda:stop[0])
            server = ThreadingHTTPServer(('127.0.0.1', 0), handler('career', guard))
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.minimum_version = ssl.TLSVersion.TLSv1_2
            tls.load_cert_chain(p / 'cert', p / 'key')
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            ctx=ssl.create_default_context(cafile=str(p/'cert')); url=f'https://localhost:{server.server_port}'
            def post(value,path='/internal/v1/security/probe'):
                req=urllib.request.Request(url+path,data=json.dumps(value).encode(),headers={'Content-Type':'application/json'})
                try:
                    with urllib.request.urlopen(req,context=ctx,timeout=5) as r: return r.status
                except urllib.error.HTTPError as e:
                    with e: return e.code
            try:
                token=issue(key,'orchestrator','career'); self.assertEqual(post(token),200); self.assertEqual(post(token),403)
                self.assertEqual(post({}),403); self.assertEqual(post(issue(key,'orchestrator','context')),403)
                self.assertEqual(post(issue(key,'orchestrator','career'),'/execute'),403)
                stop[0]=True; self.assertEqual(post(issue(key,'orchestrator','career')),403)
                with self.assertRaises(urllib.error.URLError): urllib.request.urlopen(url+'/health',timeout=3)
            finally: server.shutdown(); server.server_close(); t.join()
if __name__=='__main__': unittest.main()
