import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MANIFEST = json.loads(Path('/app/manifest.json').read_text())
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        if self.path == '/health': status, body = 200, {'status':'alive','service':MANIFEST['name']}
        elif self.path == '/ready': status, body = 503, {'status':'blocked','reason':'A2 authorization not installed'}
        else: status, body = 404, {'error':'not_found'}
        self.reply(status, body)
    def do_POST(self): self.reply(403, {'error':'execution_disabled'})
    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers(); self.wfile.write(data)
if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0',8080), Handler).serve_forever()
