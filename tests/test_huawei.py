"""Local regression for Huawei gateway: TLS, auth, bulk catalog, no remote compute."""
import json,sys,ssl,subprocess,tempfile,threading,urllib.request,urllib.error,hashlib,unittest,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'huawei'),str(ROOT/'desktop')]
from gateway import TLSReadServer,context
from huawei_client import profile_check,verify_key,validate_host,NoRedirect
import deploy
class Huawei(unittest.TestCase):
    def test_rollback_refuses_to_weaken_access_policy(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory);(target/'huawei').mkdir()
            with patch.object(deploy,'access_state_requires_protocol',return_value=True):
                with self.assertRaisesRegex(RuntimeError,'不支持当前客户端授权'):deploy.check_rollback_access(target)
                (target/'huawei/compatibility.json').write_text(json.dumps({'schema':1,'state_schema':1,'access_protocol':1}))
                deploy.check_rollback_access(target)
                (target/'huawei/compatibility.json').write_text('{}')
                with self.assertRaises(RuntimeError):deploy.check_rollback_access(target)
            with patch.object(deploy,'access_state_requires_protocol',return_value=False):deploy.check_rollback_access(target)
    def test_explicit_start_recovers_only_owned_systemd_budget(self):
        from unittest.mock import patch
        with patch.object(deploy.subprocess,'run',return_value=subprocess.CompletedProcess([],0)) as process:
            deploy.run('systemctl','start',deploy.UNIT)
            self.assertEqual([call.args[0] for call in process.call_args_list],[['systemctl','start',deploy.UNIT]])
        results=[subprocess.CompletedProcess([],1),subprocess.CompletedProcess([],0,stdout='start-limit-hit\n'),subprocess.CompletedProcess([],0),subprocess.CompletedProcess([],0)]
        with patch.object(deploy.subprocess,'run',side_effect=results) as process:
            deploy.run('systemctl','start',deploy.UNIT)
            self.assertEqual([call.args[0][1] for call in process.call_args_list],['start','show','reset-failed','start'])
        results=[subprocess.CompletedProcess(['systemctl','start',deploy.UNIT],1),subprocess.CompletedProcess([],0,stdout='exit-code\n')]
        with patch.object(deploy.subprocess,'run',side_effect=results) as process:
            with self.assertRaises(subprocess.CalledProcessError):deploy.run('systemctl','start',deploy.UNIT)
            self.assertEqual(process.call_count,2)
        with patch.object(deploy.subprocess,'run') as process:
            deploy.run('systemctl','start','unrelated.service')
            process.assert_called_once_with(['systemctl','start','unrelated.service'],check=True,timeout=120)
    def test_key_pin(self):
        from huawei_client import fingerprint
        class Key:
            def asbytes(self):return b'test-key'
        k=Key();verify_key(k,{fingerprint(k)})
        with self.assertRaises(ValueError):verify_key(k,{'bad'})
        self.assertEqual(validate_host('192.0.2.10','22',fingerprint(k))[0],'192.0.2.10')
    def test_source_path(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);z=d/'package.zip';target=d/'target';target.mkdir()
            with zipfile.ZipFile(z,'w') as f:f.writestr('FluxScope-Hub/../bad','bad')
            with self.assertRaises(ValueError):deploy.extract_source(z,target)
            with zipfile.ZipFile(z,'w') as f:
                for rel in deploy.REQUIRED:f.writestr(deploy.PREFIX+rel,(ROOT/rel).read_bytes())
            deploy.extract_source(z,target)
            self.assertTrue((target/'huawei/gateway.py').is_file())
    def test_tls_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);cert=d/'cert.pem';key=d/'key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            content=b'a,b\n1,2\n';f=d/'sample.csv';f.write_bytes(content);sha=hashlib.sha256(content).hexdigest()
            item={'id':'fixture','name':'Sample','files':{'path':{'sha256':sha,'size':len(content),'name':f.name}}}
            resources=({'datasets':[item],'models':[],'weights':[]},{sha:(f,len(content),f.stat().st_mtime_ns)})
            token='x'*40;srv=TLSReadServer(('127.0.0.1',0),token,resources,context(cert,key),d/'metrics.json');thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
            url='https://127.0.0.1:'+str(srv.server_port);ctx=ssl.create_default_context(cafile=str(cert))
            op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
            def call(path,auth=True,body=None):
                req=urllib.request.Request(url+path,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'} if auth else {},data=body)
                with op.open(req,timeout=5) as r:return r.read()
            try:
                self.assertEqual(json.loads(call('/api/resources?group=summary'))['counts']['datasets'],1)
                self.assertFalse(json.loads(call('/api/resources?group=summary'))['compute_enabled'])
                self.assertEqual(json.loads(call('/api/resources?group=datasets&view=compact&all=1'))['items'][0]['id'],'fixture')
                self.assertEqual(call('/api/blobs/'+sha),content)
                self.assertIn(b'<html',call('/workspace.html').lower())
                self.assertIn(b'<html',call('/pc.html').lower())
                self.assertEqual(json.loads(call('/fluxscope/catalog.json'))['version'],(ROOT/'VERSION').read_text().strip())
                with self.assertRaises(urllib.error.HTTPError) as e:call('/api/resources',False)
                self.assertEqual(e.exception.code,401)
                with self.assertRaises(urllib.error.HTTPError) as e:call('/api/jobs',True,b'{}')
                self.assertEqual(e.exception.code,403)
                with self.assertRaises(urllib.error.URLError):urllib.request.urlopen(url+'/health',context=ssl.create_default_context(),timeout=3)
                profile_check({'protocol':1,'url':'https://127.0.0.1:8766','token':token,'ca_pem':cert.read_text()})
                with self.assertRaises(ValueError):profile_check({'protocol':1,'url':'https://127.0.0.1:8766','token':token,'ca_pem':cert.read_text()},'192.0.2.1')
            finally:srv.shutdown();srv.server_close();thread.join(5)
if __name__=='__main__':unittest.main()
