"""Packaged GUI acceptance with explicitly simulated update dependencies.

Invokes the actual review/cancel/begin controls and real persisted workflow;
never stops user services, replaces source or downloads a firmware image.
"""
import json,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
from tkinter import ttk
from tkinter import messagebox
import update_workflow as U

def cleanup_temporary(temporary,*,clock=time.monotonic,sleep=time.sleep):
    # A read-only status probe may still hold the fixture as its Windows cwd.
    # Retry only this test-owned directory; persistent failures still fail smoke.
    deadline=clock()+3
    while True:
        try:temporary.cleanup();return
        except PermissionError:
            if clock()>=deadline:raise
            sleep(.05)

def schedule(window,manager):
    report=Path(sys.argv[sys.argv.index('--coordinated-smoke')+1]).resolve()
    temporary=tempfile.TemporaryDirectory();root=Path(temporary.name);calls=[];patches=[];phase=[0];deadline=time.monotonic()+30
    original=U.Workflow;notices=[];errors=[]
    # Exercise the packaged legacy preflight with a real held OS lock before
    # replacing external update dependencies for the GUI workflow below.
    from app.run_lock import RunLock
    with patch.object(U.C,'services_open',return_value=False):
        with RunLock(root/'runtime/runs/.compute.lock'):
            try:U.assert_idle(root)
            except ValueError as error:assert '正在执行' in str(error)
            else:raise AssertionError('packaged preflight ignored the live worker lock')
    def workflow(*args,**kwargs):
        f=original(root,'a'*40,stop=lambda:calls.append('stop'),start=lambda:calls.append('start'),reader=lambda *a:b'',sync=lambda *a:'hub-fw-1.2.32',inspect=lambda *a:'hub-fw-1.2.32')
        f.source=lambda:calls.append('source')
        def verify():
            calls.append('verify')
            if phase[0]==2:raise ValueError('controlled runtime mismatch')
        f.verify_services=verify
        return f
    for replacement in (patch.object(manager,'validate',return_value=None),patch.object(U,'Workflow',side_effect=workflow),patch.object(U,'assert_idle',return_value=None),patch.object(U,'reserve',return_value=lambda:None),patch.object(messagebox,'showinfo',side_effect=lambda title,message,**kw:notices.append((title,message))),patch.object(messagebox,'showerror',side_effect=lambda title,message,**kw:errors.append((title,message)))):
        replacement.start();patches.append(replacement)
    # The workflow under test has simulated services. A real asynchronous status
    # collector would probe that disposable project, spawning children whose cwd
    # can outlive the dialog and hold its directory open on Windows. Status
    # collection has separate packaged/watch coverage; isolate it here.
    replacement=patch.object(manager,'refresh_status',return_value=None)
    replacement.start();patches.append(replacement)
    manager.next_check=float('inf')
    manager.root=root;manager.path.set(str(root));manager.latest_sha='a'*40;manager.snapshot={'components':[]}
    def descendants(node):
        for child in node.winfo_children():
            yield child;yield from descendants(child)
    def review(cancel=False):
        manager.coordinated_update();window.update_idletasks()
        dialog=next(w for w in window.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=='联合更新')
        # Native MapNotify is processed after idle layout on Windows.
        end=time.monotonic()+3
        while not dialog.winfo_ismapped() and time.monotonic()<end:
            window.update();time.sleep(.01)
        window.update_idletasks()
        target=next(b for b in descendants(dialog) if b.winfo_class()=='TButton' and b.cget('text')==('取消' if cancel else '开始联合更新'))
        if cancel:
            # The smallest supported review window with large accessible text.
            ttk.Style(dialog).configure('SmokeReview.TButton',font=('Microsoft YaHei UI',22))
            for b in descendants(dialog):
                if b.winfo_class()=='TButton':b.configure(style='SmokeReview.TButton')
            dialog.geometry('480x320');window.update();window.update_idletasks()
        while not target.winfo_ismapped() and time.monotonic()<end:
            window.update();time.sleep(.01)
        assert target.winfo_ismapped() and target.winfo_width()>=target.winfo_reqwidth(),('review control geometry',target.winfo_ismapped(),target.winfo_width(),target.winfo_reqwidth(),dialog.geometry(),dialog.winfo_reqheight(),target.master.winfo_geometry(),target.master.master.winfo_geometry())
        for b in descendants(dialog):
            if b.winfo_class()=='TButton':
                assert b.winfo_rootx()+b.winfo_width()<=dialog.winfo_rootx()+dialog.winfo_width()
                assert b.winfo_rooty()+b.winfo_height()<=dialog.winfo_rooty()+dialog.winfo_height()
        target.invoke()
    def finish(text):
        for p in reversed(patches):p.stop()
        report.write_text(text,encoding='utf-8');cleanup_temporary(temporary);window.destroy()
    def step():
        try:
            if phase[0]==0:
                review(True);assert not calls and not (root/'private/update-workflow.json').exists();phase[0]=2;review()
            elif not manager.busy and phase[0]==2:
                state=json.loads((root/'private/update-workflow.json').read_text(encoding='utf-8'));assert state['state']=='failed' and state['stage']=='核验实际代码';assert 'mirror' not in state
                phase[0]=3;review()
            elif not manager.busy and phase[0]==3:
                state=json.loads((root/'private/update-workflow.json').read_text(encoding='utf-8'));assert state['state']=='complete' and state['device_update']=='manual'
                assert calls==['stop','source','start','verify']*2
                assert len(errors)==1 and 'runtime mismatch' in errors[0][1]
                assert len(notices)==1 and notices[0][0]=='联合更新' and 'V1.2.32' in notices[0][1]
                finish('PASS: packaged review/cancel/start/failure/retry journal; update dependencies explicitly simulated');return
            if time.monotonic()>deadline:raise TimeoutError('coordinated callback timeout')
            window.after(100,step)
        except Exception as error:
            import traceback
            finish('FAIL: phase='+str(phase[0])+' calls='+str(calls)+'\n'+traceback.format_exc())
    window.after(500,step)

