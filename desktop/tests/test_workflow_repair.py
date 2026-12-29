import json,subprocess,tempfile,sys
from pathlib import Path
from unittest.mock import Mock,patch
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import common as C
import manager as M
import releases as R

class Workflow(unittest.TestCase):
    def test_compute_token_rotation_keeps_backup_and_read_token(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'private').mkdir();(root/'private/read-token.txt').write_text('read-secret')
            C.enable_compute(root);first=(root/'private/compute-token.txt').read_text();C.enable_compute(root)
            self.assertNotEqual(first,(root/'private/compute-token.txt').read_text());self.assertTrue(list((root/'private/token-backups').glob('compute-*.txt')))
            self.assertEqual((root/'private/read-token.txt').read_text(),'read-secret')
    def test_same_source_version_does_not_overwrite_local_fixes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'private').mkdir();(root/'private/installed-commit.txt').write_text('a'*40)
            m=M.Manager.__new__(M.Manager);m.root=root;m.latest_sha='a'*40;m.note=Mock();m.status=Mock();m.action=Mock()
            with patch.object(M.messagebox,'askyesno',return_value=False) as consent:
                m.apply_update();m.action.assert_not_called();consent.assert_called_once()
            with patch.object(M.I,'source_integrity',return_value='VERIFIED'),patch.object(M.messagebox,'askyesno') as consent:
                m.apply_update();m.action.assert_not_called();m.status.set.assert_called_once();consent.assert_not_called()
    def test_command_timeout_stops_its_child_tree(self):
        fake=Mock(pid=12345,args=['fixture']);fake.communicate.side_effect=[subprocess.TimeoutExpired('fixture',1),('','')]
        child=Mock()
        import psutil
        with patch.object(C,'external_call',return_value=fake),patch.object(psutil,'Process') as process:
            process.return_value.children.return_value=[child]
            with self.assertRaisesRegex(RuntimeError,'��ʱ'):C.command('fixture',[],Path.cwd(),1)
        child.kill.assert_called_once();fake.kill.assert_called_once()

    def test_stop_includes_exact_project_external_services(self):
        with tempfile.TemporaryDirectory() as d:
            m=M.Manager.__new__(M.Manager);m.jobs={};m.note=Mock();live=[True]
            def stop(root):live[0]=False;return [123]
            with patch.object(C,'port_open',side_effect=lambda port:live[0]),patch.object(C,'stop_project_listeners',side_effect=stop) as clean:
                m.stop_impl(Path(d),'python');clean.assert_called_once_with(Path(d))
            with patch.object(C,'port_open',return_value=True),patch.object(C,'stop_project_listeners',return_value=[]),self.assertRaises(RuntimeError):m.stop_impl(Path(d),'python')

    def test_dependencies_never_install_into_selected_training_env(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=M.Manager.__new__(M.Manager);m.run=Mock()
            with patch.object(C,'command',return_value=(1,'missing')):helper=m.cache_environment(root,'C:/training/python.exe')
            self.assertIn('parquet-env',str(helper))
            self.assertEqual(m.run.call_args.args[1],str(helper));self.assertEqual(m.run.call_args.args[2][0:3],['-m','pip','install'])

    def test_subprocess_dll_and_environment_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            captured={}
            def fn(*args,**kwargs):captured.update(kwargs);return 0
            C.external_call(fn,['C:/training/python.exe','-c','pass'],env={'PATH':'C:/other-env/DLLs','PYTHONPATH':'injected'})
            self.assertNotIn('other-env',captured['env']['PATH']);self.assertNotIn('PYTHONPATH',captured['env']);self.assertEqual(captured['env']['OMP_NUM_THREADS'],'1')

    def test_system_downloader_is_bounded_and_checks_certificates(self):
        def run(args,**kwargs):
            self.assertIn('--max-time',args);self.assertIn('--connect-timeout',args);self.assertNotIn('--insecure',args);self.assertNotIn('-k',args)
            Path(args[args.index('--output')+1]).write_bytes(b'{"ok":true}')
            return Mock(returncode=0,stdout='200')
        with patch.object(R.subprocess,'run',side_effect=run):
            with R.request('https://github.com/fixture') as response:self.assertEqual(json.load(response),{'ok':True})

    def test_reenable_own_funnel_is_accepted(self):
        host='fixture.example.ts.net:443'
        config={'TCP':{'443':{'HTTPS':True}},'Web':{host:{'Handlers':{'/':{'Proxy':'http://127.0.0.1:8766'}}}},'AllowFunnel':{host:True}}
        # The fixture describes port 8766; do not inherit the developer's private network.json.
        settings={'resource_host':'127.0.0.1','resource_port':8766,'inference_port':8879,'funnel_port':443}
        with patch.object(C,'network',return_value=settings):
            self.assertEqual(C.own_funnel(config),host)
            config['Web'][host]['Handlers']['/other']={'Proxy':'http://127.0.0.1:8879'}
            with self.assertRaises(RuntimeError):C.own_funnel(config)

if __name__=='__main__':unittest.main()
