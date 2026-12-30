import sys
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'tools')]
from access_view import expiry_value,credential_state,Panel


class AccessViewTests(unittest.TestCase):
    def test_duration_permanent_and_custom(self):
        self.assertIsNone(expiry_value('永久有效',now=100))
        self.assertEqual(expiry_value('30天',now=100),100+30*86400)
        self.assertEqual(expiry_value('自定义','2','周',now=100),100+14*86400)
        for n in ('0','-1','1.5','nan','100000'):
            with self.assertRaises(ValueError):expiry_value('自定义',n,now=100)
    def test_explicit_time_and_scope_status(self):
        with self.assertRaises(ValueError):expiry_value('指定时间',absolute='bad')
        k={'revoked':0,'expires':None,'paused':0,'disconnected':0}
        self.assertEqual(credential_state(k),'有效');k['paused']=1;self.assertEqual(credential_state(k),'已暂停')
        k['expires']=10;self.assertEqual(credential_state(k,now=20),'已到期');k['revoked']=1;self.assertEqual(credential_state(k),'已撤销')


class NativeAccessTests(unittest.TestCase):
    def pump(self,predicate):
        import _tkinter,time
        deadline=time.monotonic()+3
        while not predicate():
            if time.monotonic()>deadline:self.fail('Native window did not reach its expected mapped state')
            self.w.tk.dooneevent(_tkinter.ALL_EVENTS|_tkinter.DONT_WAIT)
            self.w.update_idletasks();time.sleep(.005)
    def setUp(self):
        import tkinter as tk
        from tkinter import ttk
        import tempfile
        from types import SimpleNamespace
        import common
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        try:self.w=tk.Tk()
        except tk.TclError:
            self.tmp.cleanup();self.skipTest('Native display unavailable')
        self.addCleanup(self.w.destroy)
        import native_controls
        native_controls.theme(self.w,modern=True)
        self.errors=[];self.w.report_callback_exception=lambda *args:self.errors.append(args)
        self.tabs=ttk.Notebook(self.w);self.tabs.pack(fill='both',expand=True)
        service=ttk.Frame(self.tabs);self.tabs.add(service,text='服务与连接')
        self.m=SimpleNamespace(w=self.w,tabs=self.tabs,service_tab=service,path=tk.StringVar(value=self.tmp.name),status=tk.StringVar(),busy=False,public='')
        self.panel=Panel(self.m,self.tabs,common);self.tabs.select(self.panel.frame)
        self.w.geometry('1120x798')
        self.pump(self.w.winfo_viewable)
        self.assertTrue(self.w.winfo_viewable(),'Native fixture must be mapped before opening transient dialogs')
    def test_access_tab_follows_service_at_notebook_end(self):
        self.assertEqual(self.tabs.tabs(),(str(self.m.service_tab),str(self.panel.frame)))
    def test_grant_dialog_is_positioned_and_custom_fields_remain_reachable(self):
        import tkinter as tk
        from tkinter import ttk
        self.panel.grant_dialog({'id':'CLI_fixture','name':'测试客户端长名称'*8},'issue','resource')
        dialog=next(w for w in self.w.winfo_children() if isinstance(w,tk.Toplevel))
        def descendants(node):
            for child in node.winfo_children():
                yield child
                yield from descendants(child)
        self.w.update()
        controls=list(descendants(dialog))
        choices=next(c for c in controls if isinstance(c,ttk.Combobox) and '永久有效' in c.cget('values'))
        canvas=next(c for c in controls if isinstance(c,tk.Canvas))
        for mode in ('永久有效','自定义','指定时间'):
            choices.set(mode);self.w.update();canvas.yview_moveto(1);self.w.update()
            confirm=next(c for c in controls if isinstance(c,ttk.Button) and c.cget('text')=='确认授权')
            self.assertGreaterEqual(dialog.winfo_rootx(),0)
            self.assertGreaterEqual(dialog.winfo_rooty(),0)
            self.assertGreaterEqual(confirm.winfo_rootx(),canvas.winfo_rootx())
            self.assertLessEqual(confirm.winfo_rootx()+confirm.winfo_width(),canvas.winfo_rootx()+canvas.winfo_width())
            self.assertLessEqual(confirm.winfo_rooty()+confirm.winfo_height(),canvas.winfo_rooty()+canvas.winfo_height())
        self.assertEqual(self.errors,[])
    def test_real_buttons_pair_pause_cancel_blacklist_and_reauthorize(self):
        import _tkinter
        import time
        import tkinter as tk
        from tkinter import ttk
        from unittest.mock import patch
        from access_registry import Registry,AccessError
        p=self.panel;r=Registry(Path(self.tmp.name).resolve()/'private/access-control.sqlite3')
        p.auto.set(False);p.root=Path(self.tmp.name).resolve();p.next=float('inf');p.supported=True
        shown=[]
        def load():
            p.data=r.snapshot();p.supported=True;p.render()
        def settle():
            deadline=time.monotonic()+5
            while p.working:
                if time.monotonic()>deadline:self.fail('Access mutation did not finish')
                self.w.tk.dooneevent(_tkinter.ALL_EVENTS|_tkinter.DONT_WAIT)
                self.w.update_idletasks();time.sleep(.01)
            self.assertFalse(p.loading)
        def refreshed_snapshot(force=False):
            p.loading=True;p.read_seq+=1;p.results.put(('snapshot',(Path(self.tmp.name).resolve(),p.read_seq,p.epoch),(r.snapshot(),True)))
        def descendants(node):
            for child in node.winfo_children():
                yield child
                yield from descendants(child)
        def confirm_grant(permanent=False):
            dialog=next(w for w in self.w.winfo_children() if isinstance(w,tk.Toplevel))
            if permanent:
                combo=next(w for w in descendants(dialog) if isinstance(w,ttk.Combobox) and '永久有效' in w.cget('values'))
                combo.set('永久有效')
                next(w for w in descendants(dialog) if isinstance(w,ttk.Checkbutton) and str(w.cget('text')).startswith('确认永久')).invoke()
            else:
                next(w for w in descendants(dialog) if isinstance(w,ttk.Checkbutton) and w.cget('text')=='推理令牌').invoke()
            next(w for w in descendants(dialog) if isinstance(w,ttk.Button) and w.cget('text')=='确认授权').invoke()
            settle()
        with patch.object(p,'secret_dialog',side_effect=lambda title,values:shown.append(values)),patch.object(p,'refresh',side_effect=refreshed_snapshot),patch('access_view.messagebox.askyesno',return_value=True) as answer,patch('tkinter.simpledialog.askstring',return_value='合成测试封禁'):
            load();p.invite.invoke();settle()
            invitation=shown.pop()['invitation'];pair=r.pair(invitation,'原生按钮测试','127.0.0.1','synthetic fixture');load()
            self.assertEqual(p.selected()['state'],'pending')
            p.approve.invoke();confirm_grant()
            keys=r.claim(pair['pairing'],pair['claim_secret'])['tokens'];load()
            self.assertEqual(set(keys),{'resource','compute'})
            answer.return_value=False;p.controls['resource_pause'].invoke();load()
            self.assertEqual(credential_state(p.key(pair['client'],'resource')),'有效')
            answer.return_value=True;p.controls['resource_pause'].invoke();settle()
            self.assertEqual(credential_state(p.key(pair['client'],'resource')),'已暂停')
            self.assertEqual(credential_state(p.key(pair['client'],'compute')),'有效')
            p.controls['resource_resume'].invoke();settle()
            self.assertEqual(credential_state(p.key(pair['client'],'resource')),'有效')
            p.controls['block'].invoke();settle();self.assertEqual(p.selected()['state'],'blocked')
            p.mode.set('黑名单');self.assertEqual(len(p.table.get_children()),1)
            p.controls['unblock'].invoke();settle();p.mode.set('客户端');load()
            self.assertEqual(p.selected()['state'],'reauthorize')
            for scope in ('resource','compute'):
                with self.assertRaises(AccessError):r.authenticate(keys[scope],scope)
            p.controls['resource_issue'].invoke();confirm_grant(permanent=True)
            self.assertIsNone(p.key(pair['client'],'resource')['expires'])
            self.assertEqual(credential_state(p.key(pair['client'],'compute')),'已撤销')
            self.assertEqual(len(shown),1)
            registry_version=p.selected()['version']
            r.change(pair['client'],'pause',registry_version,scope='resource')
            p.controls['resource_revoke'].invoke();settle()
            self.assertIn('失败',p.feedback.get())
            self.assertEqual(credential_state(p.key(pair['client'],'resource')),'已暂停')
            p.controls['resource_resume'].invoke();settle()
            self.assertEqual(credential_state(p.key(pair['client'],'resource')),'有效')
        self.assertEqual(self.errors,[])
    def test_stale_observation_and_error_cannot_replace_current_authorization(self):
        p=self.panel;p.auto.set(False);p.root=Path(self.tmp.name).resolve();p.read_seq=7;p.epoch=3;p.loading=True
        c=dict(id='CLI_fixture',name='延迟响应测试',state='allowed',created=1,last=None,ip='127.0.0.1',peer='127.0.0.1',agent='fixture',version=1,reason='')
        key=dict(id='KEY_fixture',client=c['id'],scope='resource',revoked=0,disconnected=0,paused=1,expires=None,version=1)
        current={'clients':[c],'credentials':[key]};old={'clients':[dict(c,version=0)],'credentials':[dict(key,paused=0,version=0)]}
        root=Path(self.tmp.name).resolve()
        p.results.put(('snapshot',(root,7,3),(current,True)))
        p.results.put(('snapshot',(root,6,2),(old,True)))
        p.results.put(('read_error',(root,6,2),'old request error'))
        self.w.after(350,self.w.quit);self.w.mainloop()
        self.assertFalse(p.loading)
        self.assertEqual(credential_state(p.key(c['id'],'resource')),'已暂停')
        self.assertNotIn('old request error',p.feedback.get())
        self.assertEqual(str(p.controls['resource_resume'].cget('state')),'normal')
        self.assertEqual(self.errors,[])
    def test_destroy_cancels_pending_refresh_and_initial_layout(self):
        pending=(self.panel.timer,self.panel.layout_after)
        self.panel.frame.destroy()
        self.assertTrue(self.panel.closed)
        remaining=self.w.tk.call('after','info')
        for callback in pending:self.assertNotIn(callback,remaining)
    def test_task_dialog_destroy_cancels_its_pending_poll(self):
        import tkinter as tk
        p=self.panel;p.supported=True
        p.data={'clients':[dict(id='CLI_fixture',name='合成任务客户端',state='allowed',created=1,last=None,ip='127.0.0.1',peer='127.0.0.1',agent='fixture',version=1,reason='')],'credentials':[],'jobs':[]}
        p.render();before=set(self.w.tk.call('after','info'));p.tasks_button.invoke()
        dialog=next(w for w in self.w.winfo_children() if isinstance(w,tk.Toplevel))
        from tkinter import ttk
        def descendants(node):
            for child in node.winfo_children():
                yield child
                yield from descendants(child)
        buttons=[w for w in descendants(dialog) if isinstance(w,ttk.Button)]
        self.assertEqual(len(buttons),2)
        self.pump(lambda:dialog.winfo_viewable() and all(button.winfo_height()>1 for button in buttons))
        for button in buttons:
            self.assertGreaterEqual(button.winfo_height(),button.winfo_reqheight(),str(dict(text=button.cget('text'),button=button.winfo_geometry(),parent=button.master.winfo_geometry(),body=button.master.master.winfo_geometry(),dialog=dialog.winfo_geometry(),viewable=button.winfo_viewable())))
            self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),dialog.winfo_rooty()+dialog.winfo_height())
        added={timer for timer in self.w.tk.call('after','info') if str(self.w.tk.call('after','info',timer)[0]).endswith('poll')};self.assertTrue(added)
        dialog.destroy()
        self.assertFalse(added.intersection(self.w.tk.call('after','info')))
    def test_empty_and_filtered_selection_disables_actions_without_callback_errors(self):
        self.panel.render();self.panel.details()
        for scope in ('resource','compute'):
            for action in ('issue','pause','resume','expiry','revoke','disconnect'):
                self.assertEqual(str(self.panel.controls[scope+'_'+action].cget('state')),'disabled')
        self.panel.search.set('no matching client');self.w.after(20,self.w.quit);self.w.mainloop()
        self.assertEqual(self.errors,[])
    def test_scope_button_rules_and_pending_claim_are_distinct(self):
        import time
        p=self.panel;p.supported=True
        c={'id':'CLI_fixture','name':'合成客户端','state':'allowed','created':1,'last':None,'ip':'127.0.0.1','peer':'127.0.0.1','agent':'fixture','version':1,'reason':''}
        common_key={'client':c['id'],'revoked':0,'disconnected':0,'version':1,'created':1}
        p.data={'clients':[c],'credentials':[dict(common_key,id='KEY_resource',scope='resource',expires=None,paused=1),dict(common_key,id='KEY_compute',scope='compute',expires=time.time()-1,paused=0)]}
        p.render()
        self.assertEqual(str(p.controls['resource_resume'].cget('state')),'normal')
        self.assertEqual(str(p.controls['resource_pause'].cget('state')),'disabled')
        self.assertEqual(str(p.controls['compute_resume'].cget('state')),'disabled')
        p.data['credentials']=[];p.data['pairing_states']={c['id']:{'state':'approved','expires':time.time()+60}};p.render()
        self.assertEqual(str(p.controls['resource_issue'].cget('state')),'disabled')
        self.assertEqual(str(p.controls['compute_issue'].cget('state')),'disabled')
        self.assertEqual(self.errors,[])
