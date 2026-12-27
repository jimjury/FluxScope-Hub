import sys,tempfile,unittest,json,math
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import refresh_policy as RP
import task_feedback as F

class RefreshTests(unittest.TestCase):
    def test_default_presets_and_long_intervals(self):
        self.assertEqual(RP.load({}),(1800,False));self.assertEqual(list(RP.PRESETS.values()),[0,1800,3600,21600,86400])
        self.assertEqual(RP.parse('3','天'),259200);self.assertEqual(RP.parse('2','周'),1209600)
        self.assertEqual(RP.label(RP.parse('2','周')),'2周');self.assertTrue(math.isinf(RP.deadline(10,0)))
    def test_reject_invalid_values_not_silent_coercion(self):
        for value in (True,-1,1,59,1.5,'1800',None,RP.MAXIMUM+1):
            self.assertRaises(ValueError,RP.validate,value)
        for value in ('0','-1','1.2','abc','9999999'):
            self.assertRaises(ValueError,RP.parse,value,'天')
        self.assertEqual(RP.load({'refresh_seconds':'bad'}),(1800,True))

class TaskTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform=='win32','Packaged Windows updater')
    def test_updater_waits_for_matching_window_receipt_and_rolls_back_failure(self):
        import releases as U,hashlib,os
        from unittest.mock import Mock
        for success in (True,False):
            with self.subTest(success=success),tempfile.TemporaryDirectory() as d:
                root=Path(d);target=root/'FluxScope-Manager.exe';stage=root/'stage.exe';target.write_bytes(b'old');stage.write_bytes(b'new')
                def launch(*args,**kwargs):
                    if success:Path(kwargs['env']['FLUXSCOPE_UPDATE_ACK']).write_text(json.dumps({'commit':U.COMMIT,'target':str(target.resolve())}),encoding='utf-8')
                    return Mock(poll=lambda:1)
                with patch.object(sys,'argv',['stage','--install-update',str(target),hashlib.sha256(b'new').hexdigest(),'123','keep']),patch.object(sys,'executable',str(stage)),patch.dict(os.environ,{'LOCALAPPDATA':d}),patch('psutil.Process',return_value=Mock()),patch.object(U.subprocess,'Popen',side_effect=launch),patch('ctypes.windll.user32.MessageBoxW'):
                    self.assertTrue(U.special_mode())
                self.assertEqual(target.read_bytes(),b'new' if success else b'old')
                self.assertEqual(list(root.glob('*.startup-*.json')),[])
                if success:self.assertEqual(target.with_name(target.name+'.previous').read_bytes(),b'old')
    def test_window_ack_rejects_wrong_commit(self):
        import releases as U
        self.assertRaisesRegex(RuntimeError,'回执',U.validate_ack,{'commit':'wrong','target':'x'},'x.exe')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'ack.json';U.write_ack(path,Path(d)/'target.exe');U.validate_ack(json.loads(path.read_text(encoding='utf-8')),Path(d)/'target.exe');self.assertEqual(len(list(Path(d).iterdir())),1)
    def test_bounded_history_redacts_and_retains_result(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'history.json'
            for i in range(55):F.record(p,dict(action=str(i),result='token=secret https://private.example/t?q=key'))
            rows=F.history(p);self.assertEqual(len(rows),50);self.assertEqual(rows[0]['action'],'5')
            self.assertNotIn('secret',p.read_text(encoding='utf-8'));self.assertNotIn('private.example',p.read_text(encoding='utf-8'))
    def test_progress_scope_restored_after_failure(self):
        events=[]
        with self.assertRaises(ValueError),F.reporting(lambda *args:events.append(args)):
            F.stage('下载',3,10);raise ValueError()
        F.stage('should not escape');self.assertEqual(events,[('下载',3,10)])
    def test_preflight_space_and_write(self):
        with tempfile.TemporaryDirectory() as d:
            F.preflight(d);self.assertEqual(list(Path(d).iterdir()),[])
            with patch.object(F.shutil,'disk_usage',return_value=type('Space',(),{'free':1})()):
                self.assertRaisesRegex(RuntimeError,'空间不足',F.preflight,d)

class NativeRefreshTests(unittest.TestCase):
    def test_real_polling_deadline_slow_request_and_off_during_request(self):
        import manager as M,threading,time
        gate=threading.Event();entered=threading.Event();calls=[]
        def collect(*args,**kwargs):
            calls.append(1);entered.set();gate.wait(2);return {'checked':1,'components':[]}
        with tempfile.TemporaryDirectory() as d,patch.object(M.C,'ROOT',Path(d)),patch.object(M.S,'collect',side_effect=collect):
            try:w=M.tk.Tk()
            except M.tk.TclError:self.skipTest('Tk display unavailable')
            try:
                m=M.Manager(w);m.set_refresh(1800);due=m.next_check
                with patch.object(M.time,'monotonic',return_value=due-1):m.tick()
                self.assertEqual(calls,[])
                with patch.object(M.time,'monotonic',return_value=due):m.tick()
                self.assertTrue(entered.wait(1));self.assertEqual(len(calls),1)
                with patch.object(M.time,'monotonic',return_value=due+86400):m.tick()
                self.assertEqual(len(calls),1);m.set_refresh(0);gate.set()
                for _ in range(50):
                    m.tick()
                    if not m.checking:break
                    time.sleep(.01)
                self.assertFalse(m.checking);self.assertTrue(math.isinf(m.next_check));m.tick();self.assertEqual(len(calls),1)
            finally:
                gate.set()
                for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
                w.destroy()
    def test_panel_stale_events_and_duplicate_completion_do_not_report_success(self):
        import tkinter as tk
        import operation_view as V
        from tkinter import ttk
        with tempfile.TemporaryDirectory() as d,patch('tkinter.messagebox.showinfo') as info:
            try:w=tk.Tk()
            except tk.TclError:self.skipTest('Tk display unavailable')
            try:
                status=tk.StringVar();panel=V.Panel(w,ttk.Progressbar(w),status,Path(d)/'history.json')
                old=panel.begin('old');new=panel.begin('new');panel.finish(old,True,'stale',True);self.assertTrue(panel.active);info.assert_not_called()
                panel.update(old,'wrong',10,10);self.assertEqual(panel.phase,'new')
                output=Path(d)/'result.zip';output.write_bytes(b'fixture')
                panel.finish(new,True,'done',True,output);panel.finish(new,True,'duplicate',True);self.assertEqual(info.call_count,1);self.assertEqual(len(F.history(panel.path)),1);self.assertEqual(panel.output,output.parent)
                with patch('releases.open_folder') as opened:panel.open_output();opened.assert_called_once_with(output.parent)
            finally:
                for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
                w.destroy()
    def test_controls_persistence_off_manual_and_context(self):
        import manager as M
        from tkinter import TclError
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory() as d,ExitStack() as stack:
            root=Path(d);(root/'tools').mkdir();(root/'runtime').mkdir()
            stack.enter_context(patch.object(M.S,'collect',return_value={'checked':1,'components':[]}))
            stack.enter_context(patch.object(M.C,'ROOT',root));stack.enter_context(patch.object(M.messagebox,'showinfo'));stack.enter_context(patch.object(M.messagebox,'showerror'))
            try:w=M.tk.Tk()
            except TclError:self.skipTest('Tk display unavailable')
            try:
                m=M.Manager(w);m.py.set(sys.executable);self.assertEqual(m.refresh_seconds,1800)
                (root/'private').mkdir(exist_ok=True);(root/'private/manager-settings.json').write_text(json.dumps({'python':sys.executable,'device_url':'http://192.168.10.1'}));(root/'private').mkdir(exist_ok=True);(root/'private/manager-settings.json').write_text(json.dumps({'python':sys.executable,'device_url':'http://192.168.10.1'}));m.set_refresh(0);self.assertTrue(math.isinf(m.next_check));m.tick();self.assertFalse(m.checking)
                m.refresh_status();self.assertTrue(m.checking)
                import time
                for _ in range(50):
                    m.tick()
                    if not m.checking:break
                    time.sleep(.01)
                self.assertTrue(math.isinf(m.next_check));m.set_refresh(RP.parse('2','周'))
                cfg=json.loads((root/'private/manager-settings.json').read_text());self.assertEqual(cfg['refresh_seconds'],1209600);self.assertIn('python',cfg)
                m.py.set(sys.executable);self.assertEqual(m.refresh_seconds,1209600)
                other=root/'other';other.mkdir();m.path.set(str(other));self.assertEqual(m.refresh_seconds,1800)
                m.path.set(str(root));self.assertEqual(m.refresh_seconds,1209600)
            finally:
                for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
                w.destroy()

if __name__=='__main__':unittest.main()
