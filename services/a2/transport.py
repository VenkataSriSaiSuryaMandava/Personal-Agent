"""Synthetic probe transport only; never handles candidate data."""
import json, socket, ssl, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from security import Guard, Denied

def handler(name, guard):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup(); self.connection.settimeout(3)
        def log_message(self,*args): pass
        def reply(self,status,body):
            data=json.dumps(body).encode(); self.send_response(status)
            self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
        def do_GET(self):
            if self.path=='/health': self.reply(200,{'service':name,'status':'alive'})
            else: self.reply(503 if self.path=='/ready' else 404,{'status':'blocked'})
        def do_POST(self):
            if self.path!='/internal/v1/security/probe': return self.reply(403,{'error':'execution_disabled'})
            try:
                if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1: raise ValueError()
                size=int(self.headers['Content-Length'])
                if not 0<size<=2048 or self.headers.get_content_type()!='application/json': raise ValueError()
                def unique(pairs):
                    result={}
                    for k,v in pairs:
                        if k in result: raise ValueError()
                        result[k]=v
                    return result
                envelope=json.loads(self.rfile.read(size),object_pairs_hook=unique)
                result=guard.verify(envelope)
            except (Denied,ValueError,TypeError,OSError,RecursionError): return self.reply(403,{'error':'denied'})
            self.reply(200,result)
    return Handler

def serve(name, config, state):
    config=Path(config); state=Path(state)
    keys={p.stem:bytes.fromhex(p.read_text().strip()) for p in config.glob('*.key')}
    if not keys or any(len(k)!=32 for k in keys.values()): raise RuntimeError('Invalid probe keys')
    guard=Guard(name,keys,state/'replay.sqlite',lambda: not (config/'enabled').is_file())
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.minimum_version=ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(config/'server.crt',config/'server.pem')
    server=ThreadingHTTPServer(('0.0.0.0',8443),handler(name,guard))
    server.socket=tls.wrap_socket(server.socket,server_side=True); server.serve_forever()

if __name__=='__main__': serve(os.environ['AEGIS_SERVICE'],'/config','/state')
