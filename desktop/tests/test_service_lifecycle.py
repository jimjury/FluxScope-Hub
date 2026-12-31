"""GUI lifetime and real detached Python fixtures; no user assets or inference."""
import json,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import psutil
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import common as C
import manager as M

class Lifecycle(unittest.TestCase):
    def test_script_argument_cannot_impersonate_a_project_service(self):
        root=Path.cwd();entry=str(root/'tools/share_vm.py')
        self.assertFalse(C.owned_service(root,['python.exe','-c','pass',entry],root))
        self.assertFalse(C.owned_service(root,['python.exe','other.py',entry],root))
        self.assertFalse(C.owned_service(root,['python.exe','-m','example',entry],root))
        self.assertTrue(C.owned_service(root,['python.exe','-u','-B',entry],root))

    def test_stop_all_closes_funnel_and_project_processes(self):
        m=M.Manager.__new__(M.Manager);m.public='https://example.test';m.note=Mock();m.stop_impl=Mock()
        with patch.object(C,'disable_project_funnel',return_value=True) as disable:m.stop_all_impl(Path.cwd(),'python')
        disable.assert_called_once_with(Path.cwd());m.stop_impl.assert_called_once_with(Path.cwd(),'python');self.assertEqual(m.public,'')

    def test_funnel_error_does_not_prevent_stopping_services(self):
        m=M.Manager.__new__(M.Manager);m.stop_impl=Mock()
        with patch.object(C,'disable_project_funnel',side_effect=RuntimeError('unrelated route')):
            with self.assertRaisesRegex(RuntimeError,'Funnel'):m.stop_all_impl(Path.cwd(),'python')
        m.stop_impl.assert_called_once()

    def test_stop_without_tailscale_is_supported(self):
        with patch.object(C,'tailscale_executable',return_value=None),patch.object(C,'set_funnel') as change:
            self.assertFalse(C.disable_project_funnel(Path.cwd()))
        change.assert_not_called()

    def test_close_only_destroys_window(self):
        m=M.Manager.__new__(M.Manager);m.busy=False;m.jobs={'资源':Mock()};m.w=Mock();m.stop_impl=Mock()
        with patch.object(M.messagebox,'askyesno',return_value=True) as confirm:m.close()
        m.w.destroy.assert_called_once();m.stop_impl.assert_not_called();confirm.assert_called_once()

    def test_close_waits_for_an_active_maintenance_action(self):
        m=M.Manager.__new__(M.Manager);m.busy=True;m.w=Mock()
        with patch.object(M.messagebox,'showinfo') as message:m.close()
        message.assert_called_once();m.w.destroy.assert_not_called()

    def test_cancel_window_close_keeps_window_and_services(self):
        m=M.Manager.__new__(M.Manager);m.busy=False;m.w=Mock();m.stop_impl=Mock()
        with patch.object(M.messagebox,'askyesno',return_value=False):m.close()
        m.w.destroy.assert_not_called();m.stop_impl.assert_not_called()

    def test_reopen_start_reuses_service_before_it_binds_a_port(self):
        m=M.Manager.__new__(M.Manager);m.jobs={};m.note=Mock()
        with patch.object(C,'project_service_running',return_value=True),patch.object(C,'background_service') as launch:
            m.spawn('资源',Path.cwd(),sys.executable,['tools/share_vm.py'],8766)
        launch.assert_not_called();self.assertEqual(m.jobs,{})

    def test_background_has_no_gui_pipe_and_survives_launcher_exit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'tools').mkdir();(root/'runtime/app').mkdir(parents=True)
            (root/'runtime/app/worker.py').write_text('import time\ntime.sleep(60)\n')
            (root/'tools/share_vm.py').write_text(
                "import subprocess,sys,time\n"
                "p=subprocess.Popen([sys.executable,'-B','runtime/app/worker.py'])\n"
                "print('WORKER',p.pid,flush=True)\n"
                "while True:\n print('alive',flush=True);time.sleep(.1)\n")
            code=("import sys;from pathlib import Path;sys.path.insert(0,"+repr(str(Path(C.__file__).parent))+
                  ");import common as C;p=C.background_service(Path("+repr(str(root))+"),'资源',sys.executable,['tools/share_vm.py']);print(p.pid)")
            launch=C.external_call(subprocess.run,[sys.executable,'-B','-c',code],capture_output=True,text=True,timeout=10)
            self.assertEqual(launch.returncode,0,launch.stderr)
            pid=int(launch.stdout.strip());p=psutil.Process(pid);children=[]
            try:
                log=C.service_log(root,'资源');deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    if log.is_file() and b'WORKER' in log.read_bytes():break
                    time.sleep(.05)
                self.assertIn(b'WORKER',log.read_bytes());self.assertTrue(p.is_running())
                before=log.stat().st_size;time.sleep(.3);self.assertGreater(log.stat().st_size,before)
                self.assertTrue(C.project_service_running(root,'tools/share_vm.py'))
                children=p.children(recursive=True);self.assertTrue(children)
                # A newly opened manager has no in-memory handles to these processes.
                m=M.Manager.__new__(M.Manager);m.jobs={};m.note=Mock()
                with patch.object(C,'port_open',return_value=False):m.stop_impl(root,'unused')
                self.assertFalse(p.is_running());self.assertFalse(C.project_service_running(root,'tools/share_vm.py'))
                self.assertTrue(all(not child.is_running() or child.status()==psutil.STATUS_ZOMBIE for child in children))
            finally:
                C.stop_project_listeners(root)
                for child in children+[p]:
                    try:child.kill()
                    except psutil.NoSuchProcess:pass

if __name__=='__main__':unittest.main()
