import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'desktop')]
import service_identity as I
import diagnostics
import system_status as S
import component_status as D
import releases as R


class Status(unittest.TestCase):
    def test_public_success_requires_same_instance(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);identities={role:I.capture(root,role) for role in ('resource','inference')}
            remote=dict(identities['resource']);remote['instance']='f'*32
            def probe(url,*args,**kwargs):
                if url.startswith('https://'):return {'status':200,'body':{'identity':remote}}
                if 'api/device' in url:return {'status':0}
                return {'status':200,'body':{'identity':identities['inference' if ':8879' in url else 'resource']}}
            config={'TCP':{'443':{'HTTPS':True}},'Web':{'fixture.example.ts.net:443':{'Handlers':{'/':{'Proxy':'http://127.0.0.1:8766'}}}},'AllowFunnel':{'fixture.example.ts.net:443':True}}
            with patch.object(S.C,'probe',side_effect=probe),patch.object(S.C,'tailscale',return_value=('fixture','https://fixture.example.ts.net')),patch.object(S.C,'command',return_value=(0,json.dumps(config))),patch.object(D,'running',return_value=[]):
                first=S.collect(root,True)
                self.assertEqual(next(r for r in first['components'] if r['component']=='funnel')['state'],'FAILED')
                remote['instance']=identities['resource']['instance']
                second=S.collect(root,True)
                self.assertEqual(next(r for r in second['components'] if r['component']=='funnel')['state'],'CONNECTED')
                self.assertEqual(next(r for r in second['components'] if r['component']=='ota')['state'],'MISSING')

    def test_registry_rejects_pid_reuse_and_keeps_start_version(self):
        import os
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{'FLUXSCOPE_INSTANCE_DIR':temp}):
            row=D.start('manager')
            self.assertEqual(D.running('manager')[0]['revision'],R.COMMIT)
            path=Path(temp)/(row['instance']+'.json')
            row['created']-=100;path.write_text(json.dumps(row))
            self.assertEqual(D.running('manager'),[])

    def test_portable_component_location_survives_its_window_closing(self):
        import os
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{'FLUXSCOPE_INSTANCE_DIR':str(Path(temp)/'instances')}):
            image=Path(temp)/'elsewhere/FluxScope-PC.exe';image.parent.mkdir();image.write_bytes(b'MZtest')
            receipt=Path(temp)/'components/pc.json';receipt.parent.mkdir()
            receipt.write_text(json.dumps({'component':'pc','executable':str(image.resolve())}))
            self.assertEqual(D.known_image('pc'),image.resolve())
            self.assertEqual(D.running('pc'),[])
            receipt.write_text(json.dumps({'component':'pc','executable':'\\\\untrusted-server\\share\\tool.exe'}))
            self.assertIsNone(D.known_image('pc'))

    def test_tampered_event_fields_cannot_smuggle_alphanumeric_token(self):
        secret='ThisLooksLikeAValidTokenButMustNotBeExported'
        event=diagnostics.safe_event({'component':secret,'phase':secret,'code':secret,'error_type':secret,'method':secret})
        self.assertNotIn(secret,json.dumps(event))

    def test_document_current_entry_and_history_are_separate(self):
        readme=(ROOT/'README.md').read_text(encoding='utf-8')
        self.assertIn('docs/OPERATIONS_CN.md',readme)
        self.assertNotIn('待测',readme)
        self.assertNotIn('尚未上线',(ROOT/'docs/COMPONENT_RELEASE_POLICY_CN.md').read_text(encoding='utf-8'))
        for path in ('docs/history/README.md','docs/OPERATIONS_CN.md','docs/MANAGER_SERVICE_LIFECYCLE.md'):
            self.assertTrue((ROOT/path).is_file())


if __name__=='__main__':unittest.main()
