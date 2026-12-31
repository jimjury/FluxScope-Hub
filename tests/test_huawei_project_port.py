"""Project relay must use this Huawei inference instance, never another app's port."""
import json,os,socket,sys,tempfile,threading,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from remote_compute import RemoteCompute,JobError

class ProjectPort(unittest.TestCase):
    def test_configured_port_wins_for_project_get_and_post(self):
        observed=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):self.reply(None)
            def do_POST(self):self.reply(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            def reply(self,body):
                observed.append((self.command,self.path,self.headers.get('X-Project-Key'),body))
                raw=json.dumps({'configured_instance':True,'payload':body}).encode()
                self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        with tempfile.TemporaryDirectory() as directory,ThreadingHTTPServer(('127.0.0.1',0),Handler) as server,socket.socket() as unused:
            unused.bind(('127.0.0.1',0))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                compute=RemoteCompute(Path(directory),{},Path(directory)/'disabled-token',port=server.server_port)
                body={'project_key':'p'*40,'route':'/api/projects','verb':'GET'}
                with patch.dict(os.environ,HUB_INFERENCE_PORT=str(unused.getsockname()[1])):
                    self.assertTrue(compute.project_api(body)['configured_instance'])
                    result=compute.project_api(dict(body,verb='POST',payload={'action':'list'}))
                    self.assertEqual(result['payload'],{'action':'list'})
                    with self.assertRaises(JobError):compute.project_api(dict(body,route='https://elsewhere.invalid/api/projects'))
                self.assertEqual(observed,[('GET','/api/projects','p'*40,None),('POST','/api/projects','p'*40,{'action':'list'})])
            finally:server.shutdown();thread.join(timeout=3)

if __name__=='__main__':unittest.main()
