import unittest,tempfile,json,io,socket
from pathlib import Path
from unittest.mock import patch,Mock
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import common as C,setup_wizard as W

class Setup(unittest.TestCase):
    def test_empty_project_can_import_without_overwriting_an_existing_catalog(self):
        import zipfile
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
        import import_local_archive as I
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();W.initialize_project(root)
            archive=root/'fixture.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('original/config/catalog.json',json.dumps({'datasets':[{'id':'first','path':'library/x.csv'}]}));z.writestr('original/library/x.csv','x\n1\n')
            with patch.object(I,'ROOT',root/'runtime'):I.main(archive)
            cfg=root/'runtime/config/catalog.json';before=cfg.read_bytes();W.initialize_project(root)
            self.assertEqual(before,cfg.read_bytes());self.assertEqual(json.loads(before)['datasets'][0]['id'],'first')
            self.assertEqual((root/'runtime/library/x.csv').read_text(),'x\n1\n')
    def test_connection_does_not_reset_existing_preferences(self):
        with patch.object(C,'tailscale_executable',return_value='cli'),patch.object(C,'command',return_value=(0,'')) as command,patch.object(W,'detect',return_value='Running'):
            self.assertEqual(W.connect(Path.cwd()),'Running')
            self.assertEqual(command.call_args.args[1],['up','--timeout=60s'])
    def test_diagnostic_url_includes_custom_https_port(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);C.atom(root/'private/network.json',b'{"funnel_port":8443}')
            with patch.object(C,'tailscale_executable',return_value='cli'),patch.object(C,'command',return_value=(0,'{"Self":{"DNSName":"fixture.example.ts.net."}}')):
                self.assertEqual(C.tailscale(root)[1],'https://fixture.example.ts.net:8443')
    def test_manager_uses_configured_ports_and_bind_address(self):
        import manager as M
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);C.atom(root/'private/network.json',b'{"resource_host":"0.0.0.0","resource_port":9876,"inference_port":9988}')
            C.atom(root/'runtime/config/catalog.json',b'{"datasets":[{}]}')
            m=M.Manager.__new__(M.Manager);m.spawn=Mock();m.note=Mock();m.start_impl(root,'python')
            self.assertEqual(m.spawn.call_args_list[0].args[-1],9876)
            self.assertIn('0.0.0.0',m.spawn.call_args_list[0].args[-2]);self.assertEqual(m.spawn.call_args_list[1].args[-1],9988)
    def test_inference_proxy_uses_configured_environment(self):
        import os
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
        from remote_compute import RemoteCompute
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'HUB_INFERENCE_PORT':'9988'}):
            remote=RemoteCompute(Path(d),{},Path(d)/'token');remote.opener=Mock()
            remote.opener.open.return_value.__enter__=Mock(return_value=io.BytesIO(b'{}'));remote.opener.open.return_value.__exit__=Mock(return_value=False)
            remote.local('/api/bootstrap');self.assertEqual(remote.opener.open.call_args.args[0].full_url,'http://127.0.0.1:9988/api/bootstrap')
    def test_empty_computer_and_login_states(self):
        with patch.object(C,'tailscale_executable',return_value=None):self.assertIn('未安装',W.detect(Path.cwd()))
        with patch.object(C,'tailscale_executable',return_value='fixture'),patch.object(C,'command',return_value=(1,'{"BackendState":"NeedsLogin"}')):
            self.assertIn('NeedsLogin',W.detect(Path.cwd()))
    def test_invalid_network_values(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for value in ({'resource_host':'bad'},{'resource_port':8879},{'resource_port':True},{'funnel_port':9999},{'inference_port':70000}):
                C.atom(root/'private/network.json',json.dumps(value).encode())
                with self.assertRaises(ValueError):C.network(root)
    def test_config_backups_and_active_service_guard(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            ports=[]
            for _ in range(2):
                with socket.socket() as s:s.bind(('127.0.0.1',0));ports.append(s.getsockname()[1])
            cfg=dict(resource_host='127.0.0.1',resource_port=ports[0],inference_port=ports[1],funnel_port=8443)
            with patch.object(C,'project_services',return_value=[]),patch.object(C,'tailscale_executable',return_value=None):
                W.save_network(root,cfg);W.save_network(root,cfg)
            self.assertEqual(C.network(root),cfg);self.assertTrue(list((root/'private/network-backups').glob('*.json')))
            self.assertTrue(C.local_url(root).endswith(':'+str(ports[0])))
            with patch.object(C,'project_services',return_value=[Mock()]),self.assertRaises(RuntimeError):W.save_network(root,cfg)
    def test_custom_funnel_guard_and_command(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);C.atom(root/'private/network.json',b'{"resource_port":9876,"funnel_port":8443}')
            host='fixture.example.ts.net:8443'
            state={'TCP':{'8443':{'HTTPS':True}},'Web':{host:{'Handlers':{'/':{'Proxy':'http://127.0.0.1:9876'}}}},'AllowFunnel':{host:True}}
            with patch.object(C,'tailscale',return_value=('cli','')),patch.object(C,'command',return_value=(0,json.dumps(state))) as command,patch.object(C,'probe',return_value={'body':{'service':'FluxScope resource gateway'}}):
                self.assertEqual(C.set_funnel(root,True),'https://'+host)
                self.assertIn(['funnel','--bg','--https=8443','http://127.0.0.1:9876'],[call.args[1] for call in command.call_args_list])
            with self.assertRaises(RuntimeError):C.own_funnel(state)
    def test_official_download_and_signature_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(W.R,'get_json',return_value={'Exes':['../../evil.exe']}),self.assertRaises(RuntimeError):W.download_tailscale(root)
            with patch.object(W.R,'get_json',return_value={'Exes':['tailscale-setup-1.2.3.exe']}),patch.object(W.R,'request',return_value=io.BytesIO(b'fixture')),patch.object(W,'installer_signature',side_effect=RuntimeError('bad signature')):
                with self.assertRaises(RuntimeError):W.download_tailscale(root)
            self.assertFalse((root/'private/tailscale-installer.json').exists())
    def test_tampered_installer_is_not_run(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);C.atom(root/'private/tailscale-installer.json',b'{"name":"tailscale-setup-1.2.3.exe","sha256":"invalid"}');C.atom(root/'private/installers/tailscale-setup-1.2.3.exe',b'changed')
            with patch.object(W,'installer_signature') as verify,self.assertRaises(RuntimeError):W.launch_installer(root)
            verify.assert_not_called()
