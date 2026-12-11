import sys,tempfile,json,unittest
import threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from remote_compute import RemoteCompute,JobError
class History(unittest.TestCase):
 def test_real_http_compute_authority(self):
  import share_vm
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);token=root/'token';token.write_text('a'*40);c=RemoteCompute(root,{},token)
   jid='b'*32;rid='RUN_hub_'+jid;p=root/'runs'/rid;p.mkdir(parents=True);(p/'request.json').write_text(json.dumps({'hub_job':jid,'hub_intent':'c'*64}))
   c.local=lambda path:[{'id':rid,'status':'completed','model':'GRU','dataset_id':'d'}]
   server=share_vm.ReadServer(('127.0.0.1',0),'r'*40,({'models':[],'weights':[],'datasets':[]},{}));server.compute=c
   t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
   try:
    url='http://127.0.0.1:'+str(server.server_port)+'/api/jobs'
    def request(value):
     return urllib.request.Request(url,data=json.dumps({'action':'history','job':'0'*32,'compute_token':value,'compute_only':True}).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request('a'*40)) as r:self.assertEqual(json.load(r)['items'][0]['job'],jid)
    with self.assertRaises(urllib.error.HTTPError) as denied:urllib.request.urlopen(request('bad'))
    self.assertEqual(denied.exception.code,403);denied.exception.close()
   finally:server.shutdown();server.server_close();t.join()
 def test_authorization_filter_pagination_and_recovery(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);token=root/'token';token.write_text('a'*40);c=RemoteCompute(root,{},token)
   rows=[]
   for n in range(27):
    jid=format(n,'032x');rid='RUN_hub_'+jid;p=root/'runs'/rid;p.mkdir(parents=True)
    (p/'request.json').write_text(json.dumps({'hub_job':jid,'hub_intent':'b'*64}))
    rows.append({'id':rid,'status':'completed','model':'GRU','dataset_id':'d','python':'secret'})
   rows += [{'id':'RUN_private','model':'private'}, {'id':'RUN_hub_'+'f'*32}]
   body={'action':'history','compute_token':'a'*40,'job':'0'*32}
   with patch.object(c,'local',return_value=rows):
    a=c.handle(body);b=c.handle(dict(body,offset=24))
    self.assertEqual((len(a['items']),len(b['items']),a['total']),(24,3,27))
    self.assertNotIn('python',json.dumps(a));self.assertNotIn('private',json.dumps(a))
    for bad in (-1,True,'0',100001):
     with self.assertRaises(JobError):c.handle(dict(body,offset=bad))
    with self.assertRaises(JobError):c.handle(dict(body,compute_token='bad'))
    self.assertEqual(RemoteCompute(root,{},token).lookup_job(a['items'][0]['job']),'RUN_hub_'+'0'*32)
if __name__=='__main__':unittest.main()
