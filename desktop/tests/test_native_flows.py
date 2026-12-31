"""Real Tk callbacks with explicit service/serial transports; never writes a board."""
import os,sys,tempfile,time,threading,unittest
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import manager as M
import flasher as F
import component_status as CS

def dispatch(window):
    # A live heartbeat need not leave Tcl's whole event queue empty on Tk9.
    # Process a bounded native event slice, then settle idle geometry; assertions
    # below still wait for independently expected state with a fixed deadline.
    import _tkinter
    end=time.monotonic()+.05
    while time.monotonic()<end and window.tk.dooneevent(_tkinter.ALL_EVENTS|_tkinter.DONT_WAIT):pass
    window.update_idletasks()

@unittest.skipUnless(os.name=='nt','Native Windows controls')
class ManagerActions(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.tmp=self.stack.enter_context(tempfile.TemporaryDirectory());self.root=Path(self.tmp)
        (self.root/'tools').mkdir();(self.root/'runtime').mkdir();(self.root/'tools/share_vm.py').touch();(self.root/'runtime/main.py').touch()
        self.live=True;self.funnel=True
        self.stack.enter_context(patch.object(M.S,'collect',side_effect=lambda *a,**kw:self.snapshot(kw.get('public',False))))
        self.stack.enter_context(patch.object(M.messagebox,'showinfo'));self.stack.enter_context(patch.object(M.messagebox,'showerror'))
        self.answer=self.stack.enter_context(patch.object(M.messagebox,'askyesno',return_value=True))
        self.w=M.tk.Tk();self.m=M.Manager(self.w);self.m.path.set(str(self.root));self.m.py.set(sys.executable);self.m.root=self.root;self.m.next_check=float('inf');self.m.tabs.select(self.m.service_tab);dispatch(self.w);self.m.accept_snapshot(str(self.root),self.snapshot())
    def tearDown(self):
        try:
            # Tcl owns ttk progress timers; Tk 9 returns their scripts as tuples.
            # Cancel scheduling without treating native scripts as Python commands.
            for timer in self.w.tk.call('after','info'):self.w.tk.call('after','cancel',timer)
            self.w.destroy()
        finally:self.stack.close()
    def snapshot(self,public=False):
        names=('manager','pc','flasher','source','resource','inference','ota','funnel','esp32');states={'resource':'CURRENT' if self.live else 'UNREACHABLE','inference':'CURRENT' if self.live else 'UNREACHABLE','funnel':('CONNECTED' if public else 'ENABLED') if self.funnel else 'DISABLED','source':'VERIFIED','esp32':'UNREACHABLE'}
        return {'checked':time.time(),'public_checked':public,'components':[dict(component=k,installed='a'*12,running='a'*12,state=states.get(k,'RUNNING')) for k in names]}
    def button(self,role):return next(b for b in self.m.buttons if getattr(b,'_action_key','')==role)
    def pump(self,predicate,timeout=5):
        end=time.monotonic()+timeout
        while not predicate():
            if time.monotonic()>end:self.fail('UI completion timeout: '+self.m.status.get())
            dispatch(self.w);time.sleep(.01)
    def test_stop_start_busy_confirmation_and_state_derived_reenable(self):
        self.assertTrue(self.button('start').instate(['disabled']));self.answer.return_value=False
        with patch.object(self.m,'stop_all_impl') as stop:self.button('stop').invoke();stop.assert_not_called()
        self.answer.return_value=True;entered=threading.Event();finish=threading.Event()
        def stop(*args):entered.set();finish.wait(2);self.live=False;self.funnel=False
        with patch.object(self.m,'stop_all_impl',side_effect=stop):
            self.button('stop').invoke();entered.wait(1);self.assertTrue(self.button('stop').instate(['disabled']));self.assertTrue(self.button('start').instate(['disabled']));self.assertEqual(str(self.m.path_entry.cget('state')),'disabled');finish.set();self.pump(lambda:not self.m.busy and self.m.action_known)
        self.assertFalse(self.button('start').instate(['disabled']));self.assertTrue(self.button('stop').instate(['disabled']));self.assertTrue(all(str(field.cget('state'))=='normal' for field in self.m.parameter_fields))
        with patch.object(self.m,'start_impl',side_effect=lambda *a:setattr(self,'live',True)):
            self.button('start').invoke();self.pump(lambda:not self.m.busy and self.m.action_known)
        self.assertTrue(self.button('start').instate(['disabled']));self.assertFalse(self.funnel)
    def test_stale_status_never_overwrites_new_operation_context(self):
        epoch=self.m.status_epoch;self.live=False;stale=self.snapshot();self.live=True
        self.m.events.put(('snapshot',(str(self.root),epoch-1,stale)));self.m.tick();self.assertTrue(self.button('start').instate(['disabled']))
    def test_unchanged_policy_does_not_rewrite_rendered_values_or_fields(self):
        self.m.update_controls();writes=[]
        for variable in (self.m.availability,self.m.compute_text,self.m.update_info):variable.trace_add('write',lambda *args:writes.append(1))
        fields=[self.m.refresh_box,self.m.path_entry,self.m.pybox,*self.m.parameter_fields]
        with ExitStack() as stack:
            changes=[stack.enter_context(patch.object(f,'configure',wraps=f.configure)) for f in fields]
            for _ in range(50):self.m.update_controls()
            self.assertFalse(writes);self.assertTrue(all(c.call_count==0 for c in changes))
        self.m.busy=True;self.m.update_controls();self.assertTrue(all(str(f.cget('state'))=='disabled' for f in fields))
        self.m.busy=False;self.m.update_controls();self.assertEqual(str(self.m.refresh_box.cget('state')),'readonly')
    def test_public_check_delivers_valid_snapshot_after_background_completion(self):
        with patch.object(M.C,'probe',return_value={'status':200,'body':{'service':'FluxScope resource gateway'}}),patch.object(M.C,'tailscale',return_value=('fixture','https://fixture.example.ts.net')),patch.object(M.C,'token',return_value='test-token'):
            self.button('check').invoke();self.pump(lambda:not self.m.busy and self.m.action_known)
        self.assertEqual(self.m.public,'https://fixture.example.ts.net');self.assertIsNotNone(self.m.last_public);self.assertIn('公网',self.m.funnel_text.get())
    def test_updates_cannot_bypass_offline_or_latest_version_conditions(self):
        self.m.latest_sha='b'*40;self.m.update_controls();self.assertTrue(self.button('source').instate(['disabled']))
        self.live=False;self.funnel=False;self.m.accept_snapshot(str(self.root),self.snapshot());self.assertFalse(self.button('source').instate(['disabled']))
        self.m.latest_sha='';self.m.update_controls();self.assertTrue(self.button('source').instate(['disabled']))
    def test_start_waits_for_both_services_even_when_periodic_refresh_is_off(self):
        self.live=False;self.m.accept_snapshot(str(self.root),self.snapshot());self.m.set_refresh(0);count=[]
        def collect(*a,**kw):
            count.append(1);self.live=len(count)>=2;return self.snapshot()
        with patch.object(self.m,'start_impl'),patch.object(M.S,'collect',side_effect=collect):
            self.button('start').invoke();self.pump(lambda:not self.m.busy and self.m.action_known)
        self.assertGreaterEqual(len(count),2);self.assertIn('资源服务',self.m.last_result);self.assertIn('推理服务',self.m.last_result)
        self.assertEqual(self.m.next_check,float('inf'));self.assertTrue(self.button('start').instate(['disabled']))
    def test_start_rejects_a_port_that_changed_to_another_project(self):
        self.live=False;self.m.accept_snapshot(str(self.root),self.snapshot());foreign=self.snapshot()
        next(r for r in foreign['components'] if r['component']=='resource')['state']='WRONG_PROJECT'
        with patch.object(self.m,'start_impl'),patch.object(M.S,'collect',return_value=foreign):
            self.button('start').invoke();self.pump(lambda:not self.m.busy)
        self.assertIn('失败',self.m.last_result);self.assertIn('其他项目',self.m.last_result)
    def test_interpreter_change_preserves_network_draft_but_project_change_reloads(self):
        self.m.setup_fields['resource_port'].set('19876')
        self.m.py.set(sys.executable+'-fixture')
        self.assertEqual(self.m.setup_fields['resource_port'].get(),'19876')
        target=self.root/'another-project';(target/'private').mkdir(parents=True)
        (target/'private/network.json').write_text('{"resource_port":19877}')
        self.m.path.set(str(target))
        self.assertEqual(self.m.setup_fields['resource_port'].get(),'19877')

@unittest.skipUnless(os.name=='nt','Native Windows controls')
class FlasherActions(unittest.TestCase):
    def test_unchanged_policy_does_not_rewrite_status_or_flash_caption(self):
        self.ctx['refresh']();writes=[]
        for key in ('readiness','firmware_status','file_status','watcher_status'):
            self.v[key].trace_add('write',lambda *args:writes.append(1))
        b=self.button('flash')
        with patch.object(b,'configure',wraps=b.configure) as changed:
            for _ in range(50):self.ctx['refresh']()
            self.assertFalse(writes);changed.assert_not_called()
        self.v['firm'].set('missing.bin');self.assertIn('手动文件',self.v['file_status'].get());self.assertTrue(b.instate(['disabled']))
    def setUp(self):
        import tkinter as tk
        import serial.tools.list_ports
        self.tk=tk;self.stack=ExitStack();self.tmp=self.stack.enter_context(tempfile.TemporaryDirectory());self.root=Path(self.tmp);self.commands=[]
        self.stack.enter_context(patch.dict(os.environ,{'LOCALAPPDATA':self.tmp,'FLUXSCOPE_INSTANCE_DIR':str(self.root/'instances')}))
        self.stack.enter_context(patch.object(F.R,'special_mode',return_value=False));self.stack.enter_context(patch.object(F.R,'VERSION','1.2.5'))
        self.stack.enter_context(patch.object(CS,'start',return_value={'component':'flasher','version':'1.2.5','revision':'development'}))
        self.stack.enter_context(patch.object(F.D,'watcher_running',return_value=False))
        self.stack.enter_context(patch.object(serial.tools.list_ports,'comports',return_value=[]))
        # Only bypass the production singleton. User32 painting must remain real.
        import ctypes
        real_dll=ctypes.WinDLL
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch('ctypes.WinDLL',side_effect=lambda name,*a,**kw:Mock() if str(name).lower()=='kernel32' else real_dll(name,*a,**kw)))
        self.stack.enter_context(patch('ctypes.get_last_error',return_value=0))
        self.stack.enter_context(patch.object(sys,'argv',['flasher']))
        self.yes=self.stack.enter_context(patch('tkinter.messagebox.askyesno',return_value=True));self.info=self.stack.enter_context(patch('tkinter.messagebox.showinfo'));self.error=self.stack.enter_context(patch('tkinter.messagebox.showerror'))
        self.save=self.stack.enter_context(patch('tkinter.filedialog.asksaveasfilename',return_value=str(self.root/'backup.bin')))
        original=tk.Tk;created=[]
        def factory():
            w=original();w.mainloop=lambda:None;created.append(w);return w
        self.stack.enter_context(patch.object(tk,'Tk',side_effect=factory));self.engine=self.stack.enter_context(patch.object(F,'run_engine',side_effect=self.engine_call))
        F.main();self.w=created[0];self.ctx=self.w._fluxscope;self.v=self.ctx['variables'];self.c=self.ctx['commands'];self.view=self.ctx['view']
        # Startup now maps once after layout. Process that real lifecycle event
        # before cancelling the recurring test timers; never test a permanently
        # withdrawn window or silently skip its geometry assertions.
        dispatch(self.w);self.assertTrue(self.w.winfo_viewable())
        self.cancel_timers();self.c['engine']();self.pump_idle();self.v['port'].set('COM12');self.v['size'].set('4');self.file=self.root/'fixture.bin';self.file.write_bytes(b'fixture-not-a-real-image');self.v['firm'].set(str(self.file));dispatch(self.w)
    def tearDown(self):
        try:self.cancel_timers();self.w.destroy()
        finally:self.stack.close()
    def cancel_timers(self):
        for timer in self.w.tk.call('after','info'):self.w.tk.call('after','cancel',timer)
    def pump_idle(self):
        end=time.monotonic()+5
        while True:
            self.ctx['tick']();dispatch(self.w);self.cancel_timers()
            if all(str(f.cget('state'))!='disabled' for f in [self.view['ports']]):return
            if time.monotonic()>end:self.fail('UI task timeout: '+self.v['status'].get())
            time.sleep(.01)
    def engine_call(self,args,logfile,emit):
        self.commands.append(list(args))
        if 'read_flash' in args:Path(args[-1]).write_bytes(b'0'*int(args[-2],0))
    def button(self,key):return self.view['controls'][key][0]
    def test_backup_failure_never_writes_and_confirmation_can_cancel(self):
        self.yes.return_value=False;self.c['flash']();self.assertFalse(any('write_flash' in a for a in self.commands));self.yes.return_value=True
        def fail(args,*rest):
            self.commands.append(args)
            if 'read_flash' in args:raise RuntimeError('fixture backup failure')
        self.engine.side_effect=fail;self.c['flash']();self.pump_idle();self.assertIn('失败',self.v['status'].get());self.assertFalse(any('write_flash' in a for a in self.commands))
    def test_real_write_callback_locks_parameters_and_preserves_backup_order(self):
        gate=threading.Event();entered=threading.Event()
        def run(args,*rest):
            if 'read_flash' in args:entered.set();gate.wait(2)
            self.engine_call(args,*rest)
        self.engine.side_effect=run;self.c['flash']();entered.wait(1);self.assertEqual(str(self.view['ports'].cget('state')),'disabled');self.assertTrue(self.button('flash').instate(['disabled']));self.c['flash']();gate.set();self.pump_idle()
        calls=[a for a in self.commands if 'read_flash' in a or 'write_flash' in a];self.assertEqual(len(calls),2);self.assertIn('read_flash',calls[0]);self.assertIn('write_flash',calls[1]);self.assertEqual((self.root/'backup.bin').stat().st_size,4*1024**2);self.assertIn('不代表',self.v['status'].get())
    def test_backup_path_cannot_overwrite_input_and_backup_options_are_independent(self):
        self.save.return_value=str(self.file);self.c['flash']();self.error.assert_called();self.assertFalse(any('write_flash' in a for a in self.commands));self.v['backup'].set(False);self.assertTrue(self.v['software_backup'].get());self.yes.return_value=False;self.c['flash']();self.assertFalse(any('write_flash' in a for a in self.commands))
    def test_write_failure_requires_explicit_identity_recovery(self):
        def fail(args,*rest):
            if 'write_flash' in args:raise RuntimeError('fixture disconnected')
            self.engine_call(args,*rest)
        self.engine.side_effect=fail;self.c['flash']();self.pump_idle();self.assertTrue(self.button('flash').instate(['disabled']));self.assertIn('核验',self.v['readiness'].get());self.engine.side_effect=self.engine_call;self.c['identify']();self.pump_idle();self.assertFalse(self.button('flash').instate(['disabled']));self.assertIn('完整性未确认',self.v['readiness'].get())
    def test_capacity_alignment_and_missing_file_gate_before_subprocess(self):
        for address in ('1','invalid','0x400000'):
            self.v['addr'].set(address);self.assertTrue(self.button('flash').instate(['disabled']));n=len(self.commands);self.c['flash']();self.assertEqual(len(self.commands),n)
        self.v['addr'].set('0x0');self.v['firm'].set('missing.bin');self.assertTrue(self.button('flash').instate(['disabled']))
        self.v['firm'].set('invalid\0.bin');self.assertTrue(self.button('flash').instate(['disabled']))
    def test_advanced_disclosure_preserves_original_fields_values_and_locks(self):
        fields=self.view['advanced_fields'];self.assertEqual(len(fields),4)
        self.assertFalse(any(x.winfo_manager() for x in fields))
        self.v['size'].set('16');self.v['addr'].set('0x10000')
        self.view['advanced_toggle'].invoke();dispatch(self.w)
        self.assertTrue(all(x.winfo_manager()=='grid' for x in fields))
        original=tuple(fields)
        for field in fields:
            if field.winfo_class() in ('TEntry','TCombobox'):field.configure(state='disabled')
        self.view['advanced_toggle'].invoke();self.view['advanced_toggle'].invoke();dispatch(self.w)
        self.assertEqual(tuple(self.view['advanced_fields']),original)
        self.assertEqual((self.v['size'].get(),self.v['addr'].get()),('16','0x10000'))
        self.assertTrue(all(str(x.cget('state'))=='disabled' for x in fields if x.winfo_class() in ('TEntry','TCombobox')))
    def test_native_geometry_tabs_short_fields_and_operation_groups(self):
        # Hosted Windows desktops can be narrower than the requested test viewport.
        # Override Tk's screen-derived maximum; keep the actual geometry checks.
        self.w.maxsize(3000,2000)
        for scale in (1.333333,2.0):
            self.w.tk.call('tk','scaling',scale)
            for width in (850,1080,1440):
                self.w.geometry(f'{width}x850')
                for tab in self.view['tabs'].tabs():
                    self.view['tabs'].select(tab)
                    deadline=time.monotonic()+3
                    while True:
                        dispatch(self.w)
                        canvases=[c for c in (self.view['canvas'],self.view['settings_canvas']) if c.winfo_viewable()]
                        settled=self.w.winfo_width()==width and self.view['tabs'].winfo_width()==width-36 and all(c.winfo_children()[0].winfo_width()==c.winfo_width() for c in canvases)
                        if settled:
                            self.w.update_idletasks();break
                        if time.monotonic()>deadline:self.fail(f'Native viewport did not settle: scale={scale}, requested={width}, root={self.w.winfo_width()}, notebook={self.view["tabs"].winfo_width()}, canvas={[(c.winfo_width(),c.winfo_children()[0].winfo_width()) for c in canvases]}')
                    groups={}
                    for items in self.view['controls'].values():
                        for b in items:
                            if not b.winfo_viewable():continue
                            self.assertGreaterEqual(b.winfo_width(),b.winfo_reqwidth(),b.cget('text'))
                            ancestors=[];ancestor=b
                            while ancestor is not None:
                                ancestors.append((str(ancestor),ancestor.winfo_x(),ancestor.winfo_width()));ancestor=getattr(ancestor,'master',None)
                            self.assertLessEqual(b.winfo_rootx()+b.winfo_width(),self.w.winfo_rootx()+self.w.winfo_width(),(scale,width,str(tab),str(b.cget('text')).encode('unicode_escape'),ancestors))
                            groups.setdefault(b.master,[]).append(b)
                    for group in groups.values():
                        for i,a in enumerate(group):
                            for b in group[i+1:]:
                                overlap_x=min(a.winfo_x()+a.winfo_width(),b.winfo_x()+b.winfo_width())-max(a.winfo_x(),b.winfo_x())
                                overlap_y=min(a.winfo_y()+a.winfo_height(),b.winfo_y()+b.winfo_height())-max(a.winfo_y(),b.winfo_y())
                                self.assertFalse(overlap_x>0 and overlap_y>0,(a.cget('text'),b.cget('text')))
                    if tab==str(self.view['settings_tab']):
                        software=self.view['controls']['software'][0].master.master.master
                        network=self.view['controls']['network'][0].master.master.master
                        if width>=1080:
                            self.assertEqual(software.winfo_rooty(),network.winfo_rooty())
                            self.assertGreater(network.winfo_rootx(),software.winfo_rootx()+software.winfo_width())
                        else:self.assertGreater(network.winfo_rooty(),software.winfo_rooty()+software.winfo_height())
                        check=self.view['controls']['updates'][-1];update=self.view['controls']['software'][0]
                        self.assertEqual(check.winfo_rooty(),update.winfo_rooty())
if __name__=='__main__':unittest.main()
