import base64
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'cloud')]
from access_registry import Registry,AccessError
from remote_compute import RemoteCompute,JobError
import share_vm


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.now=1000000.;self.r=Registry(Path(self.tmp.name)/'access.db',lambda:self.now)
    def tearDown(self):self.tmp.cleanup()
    def current(self,cid):return next(c for c in self.r.snapshot()['clients'] if c['id']==cid)
    def enroll(self,name='phone',grants=None):
        inv=self.r.invite();p=self.r.pair(inv['invitation'],name,'127.0.0.1','test')
        self.assertEqual(self.r.claim(p['pairing'],p['claim_secret'])['state'],'pending')
        self.r.approve(p['client'],grants or {'resource':None,'compute':self.now+100},0)
        result=self.r.claim(p['pairing'],p['claim_secret'])
        return p['client'],result['tokens']
    def change(self,cid,action,**kw):return self.r.change(cid,action,self.current(cid)['version'],**kw)
    def test_scope_expiry_and_no_raw_token_storage(self):
        cid,t=self.enroll();self.assertNotEqual(t['resource'],t['compute'])
        self.assertEqual(self.r.authenticate(t['resource'],'resource')['client'],cid)
        with self.assertRaisesRegex(AccessError,'SCOPE_DENIED'):self.r.authenticate(t['resource'],'compute')
        self.now+=100
        with self.assertRaisesRegex(AccessError,'EXPIRED'):self.r.authenticate(t['compute'],'compute')
        self.assertIsNotNone(self.r.authenticate(t['resource'],'resource'))
        raw=self.r.path.read_bytes()
        for token in t.values():self.assertNotIn(token.encode(),raw)
        self.assertNotIn('digest',json.dumps(self.r.snapshot()))
    def test_pause_separate_scopes_and_restart(self):
        cid,t=self.enroll();actor=self.r.authenticate(t['resource'],'resource')
        self.change(cid,'pause',scope='resource')
        with self.assertRaisesRegex(AccessError,'PAUSED'):self.r.validate(actor)
        self.assertIsNotNone(self.r.authenticate(t['compute'],'compute'))
        reopened=Registry(self.r.path,lambda:self.now)
        with self.assertRaisesRegex(AccessError,'PAUSED'):reopened.authenticate(t['resource'],'resource')
        self.change(cid,'resume',scope='resource');self.assertIsNotNone(self.r.authenticate(t['resource'],'resource'))
    def test_block_unblock_reissue_preserves_old_revocation(self):
        cid,t=self.enroll();self.r.owns('a'*32,cid,claim=True)
        self.change(cid,'block',reason='test')
        for scope in ('resource','compute'):
            with self.assertRaisesRegex(AccessError,'BLOCKED'):self.r.authenticate(t[scope],scope)
        self.change(cid,'unblock')
        with self.assertRaisesRegex(AccessError,'REVOKED'):self.r.authenticate(t['resource'],'resource')
        new=self.change(cid,'issue',scope='resource',expires=None)['token']
        self.assertIsNotNone(self.r.authenticate(new,'resource'))
        with self.assertRaisesRegex(AccessError,'REVOKED'):self.r.authenticate(t['compute'],'compute')
        self.assertEqual(self.r.owner('a'*32),cid)
    def test_disconnect_requires_administrator_restore(self):
        cid,t=self.enroll();self.change(cid,'disconnect',scope='resource')
        for i in range(3):
            with self.assertRaisesRegex(AccessError,'DISCONNECTED'):self.r.authenticate(t['resource'],'resource')
        self.change(cid,'resume',scope='resource');self.assertIsNotNone(self.r.authenticate(t['resource'],'resource'))
    def test_pairing_single_use_secret_and_approval_conflict(self):
        inv=self.r.invite();p=self.r.pair(inv['invitation'],'phone','::1')
        with self.assertRaisesRegex(AccessError,'INVITATION_INVALID'):self.r.pair(inv['invitation'],'second','::1')
        with self.assertRaisesRegex(AccessError,'PAIRING_INVALID'):self.r.claim(p['pairing'],'x'*43)
        self.r.approve(p['client'],{'resource':None},0)
        with self.assertRaisesRegex(AccessError,'CHANGED'):self.r.approve(p['client'],{'resource':None},0)
        self.r.claim(p['pairing'],p['claim_secret'])
        with self.assertRaisesRegex(AccessError,'CONSUMED'):self.r.claim(p['pairing'],p['claim_secret'])
    def test_invalid_expiry_and_stale_operations_are_atomic(self):
        cid,t=self.enroll();v=self.current(cid)['version']
        with self.assertRaisesRegex(AccessError,'EXPIRY'):self.r.change(cid,'issue',v,scope='resource',expires=self.now)
        self.assertEqual(self.current(cid)['version'],v)
        self.assertIsNotNone(self.r.authenticate(t['resource'],'resource'))
        self.change(cid,'pause',scope='resource')
        with self.assertRaisesRegex(AccessError,'CHANGED'):self.r.change(cid,'revoke',v,scope='compute')
        self.assertIsNotNone(self.r.authenticate(t['compute'],'compute'))
    def test_lease_and_history_do_not_expose_credentials(self):
        cid,t=self.enroll();a=self.r.authenticate(t['resource'],'resource')
        rid=self.r.begin(a,'resource','127.0.0.1','test','resource');self.r.touch(rid,13,ended=True,status=200)
        row=self.r.snapshot()['requests'][0];self.assertEqual(row['bytes'],13);self.assertEqual(row['status'],200)
        self.assertNotIn(t['resource'],json.dumps(self.r.snapshot()))
    def test_ownership_rejects_other_client(self):
        cid,_=self.enroll();other,_=self.enroll('other');self.assertTrue(self.r.owns('a'*32,cid,claim=True));self.assertFalse(self.r.owns('a'*32,other,claim=True))
        self.assertEqual(self.r.owner('a'*32),cid)
    def test_approved_pending_claim_cannot_be_overwritten(self):
        inv=self.r.invite();p=self.r.pair(inv['invitation'],'pending','127.0.0.1')
        self.r.approve(p['client'],{'resource':None},0)
        with self.assertRaisesRegex(AccessError,'AWAITING_CLAIM'):self.change(p['client'],'issue',scope='resource',expires=None)
        self.assertIn('resource',self.r.claim(p['pairing'],p['claim_secret'])['tokens'])
    def test_policy_conflict_does_not_partially_apply(self):
        self.r.set_policy({'resource':True,'compute':False},0)
        with self.assertRaisesRegex(AccessError,'CHANGED'):self.r.set_policy({'resource':False,'compute':True},0)
        self.assertTrue(self.r.strict('resource'));self.assertFalse(self.r.strict('compute'))


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=Registry(self.root/'access.db')
        (self.root/'runtime/library').mkdir(parents=True);self.token='legacy-resource-'+'a'*32
        self.s=share_vm.ReadServer(('127.0.0.1',0),self.token,({'models':[],'weights':[],'datasets':[]},{}),runtime=self.root/'runtime',access=self.r)
        self.s.compute.token_path=self.root/'compute.txt';self.s.compute.token_path.write_text('b'*40)
        self.thread=threading.Thread(target=self.s.serve_forever,daemon=True);self.thread.start();self.base='http://127.0.0.1:'+str(self.s.server_port)
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def tearDown(self):self.s.shutdown();self.s.server_close();self.thread.join();self.tmp.cleanup()
    def call(self,path,body=None,token=None):
        headers={'Content-Type':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        q=urllib.request.Request(self.base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
        try:
            with self.opener.open(q,timeout=5) as r:return r.status,r.read()
        except urllib.error.HTTPError as e:return e.code,e.read()
    def enroll(self):
        inv=self.r.invite();code,raw=self.call('/api/access/pair',{'action':'request','name':'HTTP phone','invitation':inv['invitation']});self.assertEqual(code,200)
        p=json.loads(raw);self.r.approve(p['client'],{'resource':None,'compute':None},0)
        code,raw=self.call('/api/access/pair',{'action':'claim','pairing':p['pairing'],'claim_secret':p['claim_secret']});self.assertEqual(code,200)
        return p['client'],json.loads(raw)['tokens']
    def mutate(self,cid,action,scope=None,**extra):
        c=next(x for x in self.r.snapshot()['clients'] if x['id']==cid);self.r.change(cid,action,c['version'],scope=scope,**extra)
    def test_independent_tokens_http_and_legacy_compatibility(self):
        cid,t=self.enroll()
        self.assertEqual(self.call('/api/resources',token=t['resource'])[0],200)
        self.assertEqual(self.call('/api/resources',token=t['compute'])[0],403)
        body={'action':'node_info','compute_only':True,'job':'1'*32,'compute_token':t['compute']}
        with patch.object(self.s.compute,'local',return_value=[]):self.assertEqual(self.call('/api/jobs',body)[0],200)
        body['compute_token']=t['resource'];self.assertEqual(self.call('/api/jobs',body)[0],403)
        self.assertEqual(self.call('/api/resources',token=self.token)[0],200)
        self.r.strict('resource',True);self.assertEqual(self.call('/api/resources',token=self.token)[0],401)
        self.assertEqual(self.call('/api/resources',token=t['resource'])[0],200)
    def test_pause_and_global_compute_switch(self):
        cid,t=self.enroll();self.mutate(cid,'pause','resource');self.assertEqual(self.call('/api/resources',token=t['resource'])[0],403)
        body={'action':'node_info','compute_only':True,'job':'1'*32,'compute_token':t['compute']}
        with patch.object(self.s.compute,'local',return_value=[]):self.assertEqual(self.call('/api/jobs',body)[0],200)
        self.s.compute.token_path.unlink();self.assertEqual(self.call('/api/jobs',body)[0],403)
        self.mutate(cid,'resume','resource');self.assertEqual(self.call('/api/resources',token=t['resource'])[0],200)
    def test_public_routes_do_not_grant_management_or_project_access(self):
        _,t=self.enroll();self.assertEqual(self.call('/api/access/admin',{'action':'unblock'},t['resource'])[0],405)
        # Exercise the real project credential store behind an isolated upstream.
        # A missing developer/CI inference server must not determine this assertion.
        from app.project_store import Store,ProjectError
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        import os
        store=Store(self.root/'projects')
        class ProjectAuth(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                try:store.actor(self.headers.get('X-Project-Key'));status=200
                except ProjectError as error:status=error.status
                body=b'{"error":"PROJECT_AUTH_REQUIRED"}' if status!=200 else b'{}'
                self.send_response(status);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        upstream=ThreadingHTTPServer(('127.0.0.1',0),ProjectAuth)
        thread=threading.Thread(target=upstream.serve_forever,daemon=True);thread.start()
        try:
            with patch.dict(os.environ,{'HUB_INFERENCE_PORT':str(upstream.server_port)}):
                for token in t.values():self.assertEqual(self.call('/api/projects',token=token)[0],401)
        finally:upstream.shutdown();upstream.server_close();thread.join()
        self.assertEqual(self.call('/health')[0],200);self.assertEqual(self.call('/access.html')[0],200)
    def test_denied_attempt_is_visible_without_trusting_forwarded_ip(self):
        cid,t=self.enroll();self.mutate(cid,'pause','resource')
        self.assertEqual(self.call('/api/resources',token=t['resource'])[0],403)
        rows=[r for r in self.r.snapshot()['requests'] if r['client']==cid]
        self.assertEqual(rows[0]['status'],403);self.assertEqual(rows[0]['route'],'denied')
        self.assertEqual(rows[0]['ip'],'127.0.0.1')
    def test_upload_owner_isolation_even_with_known_job_id(self):
        c1,t1=self.enroll();c2,t2=self.enroll()
        body={'job':'a'*32,'action':'upload','compute_only':True,'compute_token':t1['compute'],'format':'csv','total':4,'offset':0,'chunk':base64.b64encode(b'A\n1\n').decode()}
        self.assertEqual(self.call('/api/jobs',body)[0],200)
        body['compute_token']=t2['compute'];self.assertEqual(self.call('/api/jobs',body)[0],403)
        body['compute_token']='b'*40;self.assertEqual(self.call('/api/jobs',body)[0],403)
        body['compute_token']=t1['compute'];self.assertEqual(self.call('/api/jobs',body)[0],200)
    def test_live_download_stops_and_requires_explicit_resume(self):
        import hashlib
        cid,t=self.enroll();path=self.root/'large.bin';path.write_bytes(b'x'*(16*1024*1024));st=path.stat();sha=hashlib.sha256(path.read_bytes()).hexdigest()
        self.s.blobs[sha]=(path,st.st_size,st.st_mtime_ns)
        response=self.opener.open(urllib.request.Request(self.base+'/api/blobs/'+sha,headers={'Authorization':'Bearer '+t['resource']}),timeout=5)
        self.assertEqual(len(response.read(1024)),1024)
        self.mutate(cid,'pause','resource')
        import http.client
        try:remainder=response.read()
        except http.client.IncompleteRead as e:remainder=e.partial
        finally:response.close()
        self.assertLess(len(remainder)+1024,st.st_size)
        self.assertEqual(self.call('/api/resources',token=t['resource'])[0],403)
        self.mutate(cid,'resume','resource');self.assertEqual(self.call('/api/resources',token=t['resource'])[0],200)


if __name__=='__main__':unittest.main()
