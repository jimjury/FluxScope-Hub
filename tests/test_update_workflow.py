"""Coordinated maintenance with explicit executor boundaries; no user's services changed."""
from pathlib import Path
import json,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'tools'),str(ROOT/'runtime')]
import update_workflow as U

class UpdateWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.sha='a'*40;self.calls=[]
    def flow(self,**kwargs):
        return U.Workflow(self.root,self.sha,stop=lambda:self.calls.append('stop'),start=lambda:self.calls.append('start'),reader=lambda *a:b'',install=lambda *a:(self.root/'backup',3),sync=lambda *a:'hub-fw-1.2.32',inspect=lambda *a:'hub-fw-1.2.32',**kwargs)
    def test_source_service_and_mirror_checked_in_order(self):
        f=self.flow()
        def source():self.calls.append('source')
        def verify():self.calls.append('verify')
        with patch.object(U,'assert_idle',side_effect=lambda root:self.calls.append('idle')),patch.object(f,'source',source),patch.object(f,'verify_services',verify):report=f.run()
        self.assertEqual(self.calls,['idle','stop','source','start','verify'])
        self.assertEqual(report['state'],'complete');self.assertEqual(report['device_update'],'manual')
        self.assertEqual(json.loads((self.root/'private/update-workflow.json').read_text(encoding='utf-8'))['state'],'complete')
    def test_failed_runtime_identity_stops_before_mirror_without_false_success(self):
        f=self.flow();f.sync=lambda *a:self.fail('must not sync before actual code verification')
        with patch.object(U,'assert_idle'),patch.object(f,'source'),patch.object(f,'verify_services',side_effect=ValueError('identity mismatch')):
            with self.assertRaises(ValueError):f.run()
        report=json.loads((self.root/'private/update-workflow.json').read_text(encoding='utf-8'))
        self.assertEqual(report['state'],'failed');self.assertEqual(report['stage'],'核验实际代码');self.assertNotIn('mirror',report)
    def test_active_tasks_reject_before_stop_or_source_changes(self):
        with patch.object(U,'assert_idle',side_effect=ValueError('busy')):
            with self.assertRaises(ValueError):self.flow().run()
        self.assertEqual(self.calls,[])
    def test_foreign_service_and_unknown_revision_refuse_plan(self):
        for sha,rows in [('bad',[]),(self.sha,[{'component':'resource','state':'WRONG_PROJECT'}])]:
            with self.assertRaises(ValueError):U.plan(self.root,sha,{'components':rows})
    def test_current_file_but_old_process_requires_actual_fingerprint(self):
        f=self.flow()
        with patch.object(U.C,'probe',return_value={'status':200,'body':{'identity':{'revision':self.sha}}}),patch.object(U.I,'compare',return_value='RESTART_REQUIRED'):
            with self.assertRaisesRegex(ValueError,'实际运行代码'):f.verify_services()

    def test_update_diagnostic_exports_known_stages_without_paths_or_secrets(self):
        from app.diagnostics import update_snapshot
        private=self.root/'private';private.mkdir()
        (private/'update-workflow.json').write_text(json.dumps({'format':'fluxscope.update-report.v1','revision':self.sha,'state':'failed','stage':'核验实际代码','steps':[{'stage':'停止本项目服务','state':'verified'},{'stage':'https://private.invalid/?token=secret','state':'verified'}],'backup_name':'private path','error':'secret'}))
        value=update_snapshot(self.root)
        self.assertEqual(value['stage'],'核验实际代码');self.assertEqual(len(value['steps']),1)
        self.assertNotIn('secret',json.dumps(value));self.assertNotIn('backup_name',value)

    def test_a_live_worker_blocks_update_even_after_legacy_api_port_closed(self):
        from app.run_lock import RunLock
        path=self.root/'runtime/runs/.compute.lock'
        with patch.object(U.C,'services_open',return_value=False):
            with RunLock(path):
                with self.assertRaisesRegex(ValueError,'正在执行'):U.assert_idle(self.root)
            U.assert_idle(self.root)

if __name__=='__main__':unittest.main()
