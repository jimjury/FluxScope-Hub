import sys
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'tools')]
from access_view import expiry_value,credential_state,Panel


class AccessViewTests(unittest.TestCase):
    def test_duration_permanent_and_custom(self):
        self.assertIsNone(expiry_value('������Ч',now=100))
        self.assertEqual(expiry_value('30��',now=100),100+30*86400)
        self.assertEqual(expiry_value('�Զ���','2','��',now=100),100+14*86400)
        for n in ('0','-1','1.5','nan','100000'):
            with self.assertRaises(ValueError):expiry_value('�Զ���',n,now=100)
    def test_explicit_time_and_scope_status(self):
        with self.assertRaises(ValueError):expiry_value('ָ��ʱ��',absolute='bad')
        k={'revoked':0,'expires':None,'paused':0,'disconnected':0}
        self.assertEqual(credential_state(k),'��Ч');k['paused']=1;self.assertEqual(credential_state(k),'����ͣ')
        k['expires']=10;self.assertEqual(credential_state(k,now=20),'�ѵ���');k['revoked']=1;self.assertEqual(credential_state(k),'�ѳ���')


class NativeAccessTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from tkinter import ttk
        import tempfile
        from types import SimpleNamespace
        import common
        self.tmp=tempfile.TemporaryDirectory()
        try:self.w=tk.Tk()
        except tk.TclError:
            self.tmp.cleanup();self.skipTest('Native display unavailable')
        self.errors=[];self.w.report_callback_exception=lambda *args:self.errors.append(args)
        self.tabs=ttk.Notebook(self.w);self.tabs.pack(fill='both',expand=True)
        service=ttk.Frame(self.tabs);self.tabs.add(service,text='����������')
        self.m=SimpleNamespace(w=self.w,tabs=self.tabs,service_tab=service,path=tk.StringVar(value=self.tmp.name),status=tk.StringVar(),busy=False,public='')
        self.panel=Panel(self.m,self.tabs,common);self.tabs.select(self.panel.frame)
        self.w.geometry('1120x798')
    def tearDown(self):
        self.w.destroy();self.tmp.cleanup()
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
        c={'id':'CLI_fixture','name':'�ϳɿͻ���','state':'allowed','created':1,'last':None,'ip':'127.0.0.1','peer':'127.0.0.1','agent':'fixture','version':1,'reason':''}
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
