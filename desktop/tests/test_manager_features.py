import copy
import json
from pathlib import Path
import sys
import tempfile
import zipfile
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import common as C
import manager as M


def config():
    host='fixture.example.ts.net:443'
    return {'TCP':{'443':{'HTTPS':True}},'Web':{host:{'Handlers':{'/':{'Proxy':'http://127.0.0.1:8766'}}}},'AllowFunnel':{host:True}}


class Features(unittest.TestCase):
    def test_diagnostic_export_can_validate_a_project_not_yet_deployed(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);m=M.Manager.__new__(M.Manager);m.path=Mock();m.path.get.return_value=str(root)
            self.assertEqual(m.validate(False,False),root.resolve())
            with self.assertRaises(RuntimeError):m.validate(False)
    def test_sync_ota_mirror_callback(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'tools').mkdir()
            m=M.Manager.__new__(M.Manager);m.note=Mock()
            m.action=lambda name,fn,*args:fn(root,'unused')
            with self.assertRaisesRegex(RuntimeError,'服务源码'):m.sync_ota_mirror()
            (root/'tools'/'ota_mirror.py').touch()
            with patch.object(M.ota_mirror,'sync',return_value='hub-fw-1.2.4') as sync,patch.object(M.ota_mirror,'inspect_local',return_value='hub-fw-1.2.4') as inspect:
                m.sync_ota_mirror()
                self.assertEqual(sync.call_args.args[0],root/'private'/'ota-mirror');inspect.assert_called_once_with(root/'private'/'ota-mirror')
            self.assertIn('hub-fw-1.2.4',[c.args[0] for c in m.note.call_args_list])

    def test_funnel_existing_own_configuration_can_be_enabled_and_disabled(self):
        with tempfile.TemporaryDirectory() as d,patch.object(C,'tailscale',return_value=('fixture','https://fixture')),patch.object(C,'probe',return_value={'status':200,'body':{'service':'FluxScope resource gateway'}}):
            state=config();calls=[]
            def command(exe,args,root,timeout=30):
                nonlocal state
                calls.append(args)
                if args==['funnel','status','--json']:return 0,json.dumps(state)
                state={} if args[-1]=='off' else config()
                return 0,''
            with patch.object(C,'command',side_effect=command):
                self.assertTrue(C.set_funnel(Path(d),True).startswith('https://'))
                self.assertEqual(C.set_funnel(Path(d),False),'')
            self.assertTrue(list((Path(d)/'private').glob('funnel-before-*.json')))

    def test_funnel_refuses_unrelated_routes(self):
        bad=config();bad['Web']['fixture.example.ts.net:443']['Handlers']['/other']={'Proxy':'http://localhost:9999'}
        with self.assertRaises(RuntimeError):C.own_funnel(bad)
        bad=config();bad['TCP']['8443']={'HTTPS':True}
        with self.assertRaises(RuntimeError):C.own_funnel(bad)

    def test_cache_cleanup_keeps_originals_and_current_cache(self):
        with tempfile.TemporaryDirectory() as d,patch.object(C,'port_open',return_value=False):
            root=Path(d);cache=root/'runtime/library/hub_parquet';cache.mkdir(parents=True)
            old=cache/('a'*64+'.v1.parquet');old.write_bytes(b'old')
            current=cache/('b'*64+'.v2.parquet');current.write_bytes(b'current')
            source=cache/'original.csv';source.write_bytes(b'x\n1\n')
            size,_=C.cleanup_cache(root)
            self.assertEqual(size,3);self.assertFalse(old.exists());self.assertTrue(current.exists());self.assertTrue(source.exists())

    def test_dependency_button_uses_separate_environment(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=M.Manager.__new__(M.Manager);m.offline=Mock();m.run=Mock()
            m.action=lambda name,fn,*args:fn(root,'C:/training/python.exe')
            with patch.object(M.messagebox,'askyesno',return_value=True),patch.object(C,'command',return_value=(1,'')):m.deps()
            commands=m.run.call_args_list
            self.assertEqual(commands[0].args[2][0:2],['-m','venv'])
            self.assertIn('private',commands[1].args[1]);self.assertIn('parquet-env',commands[1].args[1])
            self.assertNotEqual(commands[1].args[1],'C:/training/python.exe')

    def test_diagnostic_fails_on_unhealthy_service(self):
        m=M.Manager.__new__(M.Manager);m.note=Mock()
        with tempfile.TemporaryDirectory() as d:
            m.action=lambda name,fn,*args:fn(Path(d),'python')
            with patch.object(C,'token',return_value='fixture'),patch.object(C,'probe',return_value={'status':500}):
                with self.assertRaises(RuntimeError):m.check()

    def test_import_is_blocked_while_running(self):
        m=M.Manager.__new__(M.Manager);m.jobs={}
        with patch.object(C,'port_open',return_value=True),self.assertRaises(RuntimeError):m.offline()

    def test_copy_token_does_not_write_token_to_log(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=M.Manager.__new__(M.Manager);m.root=root;m.validate=Mock();m.w=Mock();m.status=Mock();m.note=Mock()
            with patch.object(C,'token',return_value='private-test-secret'):m.copy_token()
            m.w.clipboard_append.assert_called_once_with('private-test-secret');m.note.assert_not_called()

    def test_export_and_clear_diagnostic_display(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'diagnostic.zip';m=M.Manager.__new__(M.Manager);m.log=Mock();m.log.get.return_value='SECRET_RAW_LOG'
            m.action=lambda name,fn,*args:fn(Path(d),'unused')
            with patch.object(M.filedialog,'asksaveasfilename',return_value=str(p)),patch.object(M.S,'collect',return_value={'components':[]}):m.export_log()
            with zipfile.ZipFile(p) as archive:
                self.assertIn('status.json',archive.namelist())
                self.assertNotIn(b'SECRET_RAW_LOG',b''.join(archive.read(n) for n in archive.namelist()))
            m.log.get.assert_not_called();m.clear_log();m.log.delete.assert_called_with('1.0','end')


if __name__=='__main__':unittest.main()
