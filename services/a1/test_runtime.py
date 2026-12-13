import json, pathlib, tempfile, unittest, threading, urllib.request, urllib.error
from unittest.mock import patch
import importlib.util
class ContractTest(unittest.TestCase):
    def test_services(self):
        root=pathlib.Path(__file__).parent
        for manifest in root.glob('*/manifest.json'):
            with patch('pathlib.Path.read_text', return_value=manifest.read_text()):
                spec=importlib.util.spec_from_file_location('runtime',root/'runtime.py')
                mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            server=mod.ThreadingHTTPServer(('127.0.0.1',0),mod.Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            url='http://127.0.0.1:'+str(server.server_port)
            try:
                with urllib.request.urlopen(url+'/health') as r: self.assertEqual(json.load(r)['service'],manifest.parent.name)
                for path,method,code in [('/ready','GET',503),('/unknown','GET',404),('/execute','POST',403)]:
                    with self.assertRaises(urllib.error.HTTPError) as e: urllib.request.urlopen(urllib.request.Request(url+path,method=method))
                    self.assertEqual(e.exception.code,code); e.exception.close()
            finally: server.shutdown(); server.server_close(); thread.join()
if __name__=='__main__': unittest.main()
