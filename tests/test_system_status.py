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
import setup_wizard as W


class Status(unittest.TestCase):
    def test_explicit_device_origin_is_read_only_and_separate_from_mirror(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'private').mkdir();(root/'private/manager-settings.json').write_text(json.dumps({'device_url':'http://device.example:8080/'}))
            def probe(url,**kwargs):
                return {'status':200,'body':{'protocol':'hub-4','version':'1.2.30'}} if url=='http://device.example:8080/api/device/status' else {'status':0}
            with patch.object(S.C,'probe',side_effect=probe) as calls,patch.object(S.C,'tailscale_executable',return_value=None),patch.object(S.C,'port_open',return_value=False),patch.object(S.C,'project_service_running',return_value=False),patch.object(D,'running',return_value=[]):
                snapshot=S.collect(root)
            device=next(row for row in snapshot['components'] if row['component']=='esp32');self.assertEqual((device['state'],device['running']),('RUNNING','1.2.30'))
            self.assertEqual(next(row for row in snapshot['components'] if row['component']=='ota')['state'],'MISSING')
            self.assertTrue(all(call.args[0].startswith(('http://127.0.0.1:','http://device.example:8080/')) for call in calls.call_args_list))

    def test_invalid_device_configuration_does_not_fail_other_components(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'private').mkdir();(root/'private/manager-settings.json').write_text(json.dumps({'device_url':'http://user:secret@device/'}))
            with patch.object(S.C,'probe',return_value={'status':0}) as calls,patch.object(S.C,'tailscale_executable',return_value=None),patch.object(S.C,'port_open',return_value=False),patch.object(S.C,'project_service_running',return_value=False),patch.object(D,'running',return_value=[]):snapshot=S.collect(root)
            self.assertFalse(snapshot.get('check_failed',False));self.assertEqual(next(row for row in snapshot['components'] if row['component']=='esp32')['state'],'INVALID_ENDPOINT')
            self.assertFalse(any('secret' in call.args[0] for call in calls.call_args_list))

    def test_first_deployment_uses_independent_source_channel(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(W.C,'project_services',return_value=[]),patch.object(R,'source_release',return_value='b'*40),patch.object(R,'latest_release') as legacy,patch.object(W.C,'update',return_value=('backup',5)) as update:
            root=Path(temp);self.assertEqual(W.install_source(root),('backup',5))
            update.assert_called_once_with(root,'b'*40);legacy.assert_not_called()
            self.assertEqual(json.loads((root/'runtime/config/catalog.json').read_text()),{'models':[],'weights':[],'datasets':[]})

    def test_new_environment_uses_the_validated_torchscript_baseline(self):
        self.assertEqual(W.CPU_TORCH,'torch==2.15.0')
        self.assertIn(W.CPU_TORCH,(ROOT/'.github/workflows/hub3-tests.yml').read_text(encoding='utf-8'))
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

    def test_invalid_configuration_still_produces_a_diagnostic_bundle(self):
        import zipfile
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'private').mkdir();(root/'private/network.json').write_text(json.dumps({'resource_port':'INVALID_PRIVATE_VALUE'}))
            snapshot=S.collect(root)
            self.assertTrue(snapshot['check_failed'])
            self.assertTrue(all(row['state']=='FAILED' for row in snapshot['components']))
            output=root/'support.zip';S.export(root,output,snapshot)
            with zipfile.ZipFile(output) as archive:
                raw=b''.join(archive.read(name) for name in archive.namelist()).decode()
                self.assertIn('STATUS_CHECK_FAILED',raw);self.assertNotIn('INVALID_PRIVATE_VALUE',raw)

    def test_document_current_entry_and_history_are_separate(self):
        readme=(ROOT/'README.md').read_text(encoding='utf-8')
        self.assertIn('docs/OPERATIONS_CN.md',readme)
        self.assertNotIn('待测',readme)
        self.assertNotIn('尚未上线',(ROOT/'docs/COMPONENT_RELEASE_POLICY_CN.md').read_text(encoding='utf-8'))
        for path in ('docs/history/README.md','docs/OPERATIONS_CN.md','docs/MANAGER_SERVICE_LIFECYCLE.md'):
            self.assertTrue((ROOT/path).is_file())


if __name__=='__main__':unittest.main()
