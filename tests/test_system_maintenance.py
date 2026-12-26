"""Failure-oriented contracts for identity, correlation and support exports."""
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request
import zipfile
import shutil
import subprocess
import urllib.error
import ast
import re

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'desktop')]
import service_identity as I
import diagnostics as D
import common as C


class Maintenance(unittest.TestCase):
    def test_declared_job_failures_keep_their_specific_safe_code(self):
        codes=set()
        for node in ast.walk(ast.parse((ROOT/'tools/remote_compute.py').read_text(encoding='utf-8'))):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='JobError' and len(node.args)>1 and isinstance(node.args[1],ast.Constant) and isinstance(node.args[1].value,str):
                code=node.args[1].value.split(':',1)[0]
                if re.fullmatch('[A-Z][A-Z0-9_]*',code):codes.add(code)
        self.assertTrue(codes)
        self.assertEqual(codes-D.CODES,set(),'Add new fixed error codes to the redacted diagnostic allowlist')
        for code in codes:self.assertEqual(D.safe_event({'code':code})['code'],code)

    def test_transport_cause_is_typed_without_exporting_its_message(self):
        error=urllib.error.URLError(PermissionError(13,'PRIVATE_TOKEN_MUST_STAY_PRIVATE'))
        fields=D.safe_event(D.exception_fields(error))
        self.assertEqual(fields['error_type'],'URLError');self.assertEqual(fields['cause_type'],'PermissionError');self.assertEqual(fields['errno'],13)
        self.assertNotIn('PRIVATE_TOKEN',json.dumps(fields))
        self.assertEqual(D.safe_event({'exit_code':3221225781})['exit_code'],3221225781)

    def test_worker_failures_preserve_safe_reasons(self):
        with tempfile.TemporaryDirectory() as temp:
            runtime=Path(temp);app=runtime/'app';app.mkdir();(app/'__init__.py').touch()
            for name in ('worker.py','storage.py','run_lock.py','diagnostics.py'):shutil.copy2(ROOT/'runtime/app'/name,app/name)
            out=runtime/'runs/RUN_fixture';out.mkdir(parents=True);request=out/'request.json';request.write_text('{}')
            result=subprocess.run([sys.executable,'-B',str(app/'worker.py'),str(request)],cwd=runtime,capture_output=True,timeout=15)
            self.assertEqual(result.returncode,1)
            failure=json.loads((out/'failure.json').read_text())
            self.assertEqual(failure['diagnostic']['error_type'],'ModuleNotFoundError')
            from app import server
            fields=server.failure_fields(out)
            self.assertEqual(fields['error_type'],'ModuleNotFoundError')
            self.assertNotIn(str(runtime),json.dumps(fields))

    def test_real_project_sources_match_the_running_resource_service(self):
        import share_vm
        server=share_vm.ReadServer(('127.0.0.1',0),'x'*43,({'models':[],'weights':[],'datasets':[]},{}))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with urllib.request.urlopen('http://127.0.0.1:'+str(server.server_port)+'/health',timeout=5) as response:
                value={'status':response.status,'body':json.load(response)}
            self.assertEqual(I.compare(ROOT,'resource',value),'CURRENT')
            self.assertEqual(value['body']['identity']['revision'],I.revision(ROOT))
        finally:server.shutdown();server.server_close();thread.join(2)

    def test_running_identity_survives_same_version_disk_replacement(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'tools').mkdir();path=root/'tools/share_vm.py';path.write_text('a=1')
            stamp=I.capture(root,'resource');reply={'status':200,'body':{'identity':stamp}}
            self.assertEqual(I.compare(root,'resource',reply),'CURRENT')
            path.write_text('a=2')
            self.assertEqual(I.compare(root,'resource',reply),'RESTART_REQUIRED')
            self.assertEqual(stamp['source_sha256'],reply['body']['identity']['source_sha256'])
            reply['body']['identity']=I.capture(root,'resource')
            self.assertEqual(I.compare(root,'resource',reply),'CURRENT')
            reply['body']['identity']['project']='0'*32
            self.assertEqual(I.compare(root,'resource',reply),'WRONG_PROJECT')

    def test_unknown_and_foreign_service_never_green(self):
        for body,state in [({},'WRONG_SERVICE'),({'service':'FluxScope resource gateway'},'LEGACY_UNVERIFIED'),([], 'INVALID_HEALTH')]:
            self.assertEqual(I.compare(ROOT,'resource',{'status':200,'body':body}),state)
        self.assertEqual(I.compare(ROOT,'resource',{'status':0}),'UNREACHABLE')

    def archive(self):
        output=io.BytesIO()
        with zipfile.ZipFile(output,'w') as archive:
            for name in ('tools/start_vm.py','tools/share_vm.py','runtime/app/hub.py'):
                archive.writestr('repo/'+name,'a=1\n')
            archive.writestr('repo/private/read-token.txt','NEVER_COPY')
        output.seek(0);return output

    def test_source_receipt_and_late_update_failure_rollback(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(C,'services_open',return_value=False),patch.object(C,'project_services',return_value=[]):
            root=Path(temp)
            C.apply_zip(root,self.archive(),'a'*40)
            self.assertEqual(I.source_integrity(root),'VERIFIED')
            self.assertFalse((root/'private/read-token.txt').exists())
            (root/'tools/start_vm.py').write_text('a=2')
            self.assertEqual(I.source_integrity(root),'MODIFIED')
            old=(root/'private/source-receipt.json').read_bytes();atom=C.atom
            failed=False
            def fail(path,data):
                nonlocal failed
                if Path(path).name=='installed-commit.txt' and not failed:
                    failed=True;raise OSError('TEST_SECRET_MUST_NOT_LEAK')
                return atom(path,data)
            with patch.object(C,'atom',side_effect=fail),self.assertRaises(OSError):
                C.apply_zip(root,self.archive(),'b'*40)
            self.assertEqual((root/'private/source-receipt.json').read_bytes(),old)
            self.assertEqual(I.revision(root),'a'*40)
            self.assertEqual((root/'tools/start_vm.py').read_text(),'a=2')

    def test_update_rejects_service_not_yet_listening(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(C,'services_open',return_value=False),patch.object(C,'project_services',return_value=[object()]):
            with self.assertRaises(RuntimeError):C.apply_zip(Path(temp),self.archive(),'a'*40)
            self.assertFalse((Path(temp)/'tools').exists())

    def test_export_excludes_payloads_credentials_paths_and_raw_logs(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);identity={'component':'resource','revision':'a'*40,'instance':'b'*32}
            secret='PRIVATE_TOKEN_Abc123'
            D.emit(root,identity,'catalog','HTTP_ERROR',status=403,error_type='PermissionError',url='https://user:'+secret+'@host/private',message=secret,path=str(root),request_id='c'*32)
            (root/'private/read-token.txt').write_text(secret)
            (root/'private/resource.log').write_text(secret)
            dest=root/'support.zip';D.export_bundle(root,dest,{'components':[{'component':'resource','installed':'a'*12,'running':'a'*12,'state':'CURRENT','path':str(root),'token':secret}]})
            with zipfile.ZipFile(dest) as archive:
                self.assertEqual(set(archive.namelist()),{'status.json','events.jsonl','README.txt'})
                raw=b''.join(archive.read(n) for n in archive.namelist()).decode()
            for denied in (secret,str(root),'read-token','https://','user:'):self.assertNotIn(denied,raw)
            self.assertIn('PermissionError',raw);self.assertIn('c'*32,raw)

    def test_request_id_propagates_without_payload_logging(self):
        import share_vm
        with tempfile.TemporaryDirectory() as temp,patch.object(share_vm,'ROOT',Path(temp)):
            root=Path(temp);server=share_vm.ReadServer(('127.0.0.1',0),'x'*43,({'models':[],'weights':[],'datasets':[]},{}),ota_root=root/'no-mirror')
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                url='http://127.0.0.1:'+str(server.server_port)+'/health'
                request=urllib.request.Request(url,headers={'X-Flux-Request-ID':'d'*32,'Authorization':'Bearer SECRET_HEADER'})
                with urllib.request.urlopen(request) as reply:
                    first=json.load(reply);self.assertEqual(reply.headers['X-Flux-Request-ID'],'d'*32)
                self.assertEqual(first['identity'],server.identity)
                # A newly written version marker must not change running service identity.
                (root/'private').mkdir(exist_ok=True);(root/'private/installed-commit.txt').write_text('e'*40)
                with urllib.request.urlopen(url) as reply:self.assertEqual(json.load(reply)['identity'],first['identity'])
            finally:server.shutdown();server.server_close();thread.join(2)
            raw=(root/'private/diagnostics/resource.jsonl').read_text()
            self.assertIn('d'*32,raw);self.assertNotIn('SECRET_HEADER',raw)
            self.assertEqual(D.REQUEST_ID.get(),'')


if __name__=='__main__':unittest.main()
