"""FluxScope VM manager; packaged by GitHub Actions as a portable Windows EXE."""
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from tkinter import font as tkfont
import sys,os,threading,queue,time,subprocess,json,webbrowser,ctypes
from pathlib import Path
import common as C
import releases as R
import setup_wizard as W
import native_layout as L
import native_paint
import native_controls as N
if not getattr(sys,'frozen',False):sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import ota_mirror
import diagnostics
import service_identity as I
import component_status as D
import system_status as S
import manager_view as V
import control_state as P
import refresh_policy as RP
import task_feedback as F
import operation_view as OV
import access_view as AV
import update_workflow as U

class Manager:
    def __init__(self,w):
        self.w=w;self.root=C.ROOT;self.jobs={};self.busy=False;self.events=queue.Queue();self.public='';self.latest_sha='';self.release=None;self.buttons=[]
        self.snapshot={'components':[]};self.snapshot_root=None;self.checking=False;self.next_check=0;self.identity={'component':'manager','version':R.VERSION,'revision':R.COMMIT}
        if D.CURRENT:self.identity=dict(D.CURRENT)
        self.status_epoch=0;self.checking_epoch=None;self.action_known=False;self.last_result='';self.selected_component=None;self.verified_snapshot=None;self.last_public=None
        V.build(self,w,C,R)
        self.access_panel=AV.Panel(self,self.tabs,C)
        self.load_refresh();self.task_panel=OV.Panel(self.progress.master,self.progress,self.status,self.root/'private/manager-operations.json')
        self.path.trace_add('write',lambda *args:self.context_changed())
        self.py.trace_add('write',lambda *args:self.context_changed())
        w.protocol('WM_DELETE_WINDOW',self.close);w.after(300,self.tick)
        for label in ('��Դ','����'):
            log=C.service_log(self.root,label)
            if log.is_file():
                with log.open('rb') as previous:
                    previous.seek(max(0,log.stat().st_size-8192));tail=previous.read().decode('utf-8',errors='replace')
                self.note(label+' ��̨��־�����Ƭ�Σ�\n'+tail)
    def btn(self,parent,label,fn,accent=False):
        key=V.ROLES.get(label,'operation');b=ttk.Button(parent,text=label,command=lambda:self.request(key,fn),style='Accent.TButton' if accent else 'TButton');b._action_key=key;self.buttons.append(b)
        if not hasattr(parent,'_buttons'):
            parent._buttons=[]
            try:parent.pack_configure(fill='x')
            except tk.TclError:pass
            def layout(event=None):
                width=max(parent.winfo_width(),1);x=0;y=3;line_height=0
                for button in parent._buttons:
                    needed=button.winfo_reqwidth()+8
                    if x and x+needed>width:y+=line_height+6;x=0;line_height=0
                    height=button.winfo_reqheight();button.place(x=x,y=y,width=button.winfo_reqwidth(),height=height);x+=needed;line_height=max(line_height,height)
                parent.configure(height=y+line_height+3)
            parent.bind('<Configure>',layout,add='+');parent._layout_buttons=layout
        parent._buttons.append(b);b.place(x=0,y=0)
        parent.after_idle(parent._layout_buttons)
        return b
    def context_changed(self):
        if not hasattr(self,'status_epoch'):return
        self.status_epoch+=1;self.action_known=False;self.checking=False;self.checking_epoch=None;self.snapshot={'components':[]};self.public='';self.release=None;self.latest_sha='';self.next_check=0
        if hasattr(self,'setup_fields'):
            try:
                target=Path(self.path.get()).resolve()
                if target!=getattr(self,'setup_root',None):
                    cfg=C.network(target)
                    for key,value in self.setup_fields.items():value.set(str(cfg[key]))
                    self.setup_root=target
            except (ValueError,OSError,TypeError):pass
        self.load_refresh();self.status.set('�����Ѹ��ģ�����鵱ǰ��Ŀ״̬');self.update_controls()
    def load_refresh(self):
        try:root=Path(self.path.get()).resolve()
        except (OSError,ValueError):
            self.refresh_seconds=RP.DEFAULT;self.refresh_choice.set(RP.label(RP.DEFAULT));self.next_check=float('inf');return
        self.refresh_seconds,invalid=RP.load(C.read_json(root/'private/manager-settings.json',{}))
        self.refresh_choice.set(RP.label(self.refresh_seconds));self.next_check=0
        if hasattr(self,'task_panel'):self.task_panel.path=root/'private/manager-operations.json'
        if invalid:self.note('�Զ�ˢ��������Ч����ʹ��30���ӣ���ѡ�񲢱�������')
    def set_refresh(self,seconds):
        seconds=RP.validate(seconds);root=Path(self.path.get()).resolve()
        cfg=C.read_json(root/'private/manager-settings.json',{})
        if not isinstance(cfg,dict):cfg={}
        cfg['refresh_seconds']=seconds
        C.atom(root/'private/manager-settings.json',json.dumps(cfg).encode())
        self.refresh_seconds=seconds;self.refresh_choice.set(RP.label(seconds));self.next_check=RP.deadline(time.monotonic(),seconds)
        self.status.set('�Զ�ˢ���ѹر�' if not seconds else '�Զ�ˢ�¼���ѱ��棺'+RP.label(seconds))
    def refresh_selected(self,event=None):
        if getattr(self,'refresh_dialog',None) is not None and self.refresh_dialog.winfo_exists():self.refresh_dialog.lift();self.refresh_dialog.focus_set();return
        choice=self.refresh_choice.get()
        if choice in RP.PRESETS:
            try:self.set_refresh(RP.PRESETS[choice])
            except (OSError,ValueError) as e:self.refresh_choice.set(RP.label(self.refresh_seconds));messagebox.showerror('�Զ�ˢ��',str(e))
            return
        self.refresh_choice.set(RP.label(self.refresh_seconds));dialog=tk.Toplevel(self.w);self.refresh_dialog=dialog;dialog.title('�Զ���ˢ�¼��');dialog.transient(self.w);dialog.resizable(False,False)
        body=ttk.Frame(dialog,padding=18);body.pack(fill='both',expand=True)
        ttk.Label(body,text='ˢ�¼����1������52�ܣ�').grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,8))
        number=tk.StringVar(value='1');unit=tk.StringVar(value='��');entry=ttk.Entry(body,textvariable=number,width=10);entry.grid(row=1,column=0,padx=(0,8))
        ttk.Combobox(body,textvariable=unit,values=list(RP.UNITS),state='readonly',width=8).grid(row=1,column=1)
        def save():
            try:self.set_refresh(RP.parse(number.get(),unit.get()))
            except (OSError,ValueError) as e:messagebox.showerror('�Զ�ˢ��',str(e),parent=dialog);entry.focus_set();return
            dialog.destroy()
        ttk.Button(body,text='����',command=save).grid(row=2,column=0,pady=(14,0));ttk.Button(body,text='ȡ��',command=dialog.destroy).grid(row=2,column=1,pady=(14,0));dialog.bind('<Escape>',lambda e:dialog.destroy())
        dialog.update_idletasks();dialog.geometry('+'+str(max(0,self.w.winfo_rootx()+(self.w.winfo_width()-dialog.winfo_reqwidth())//2))+'+'+str(max(0,self.w.winfo_rooty()+(self.w.winfo_height()-dialog.winfo_reqheight())//2)));entry.focus_set()
    def retry_operation(self):
        if self.busy:return
        if self.task_context!=str(Path(self.path.get()).resolve()):messagebox.showinfo('����','��Ŀ���л������ڵ�ǰ��Ŀ����ѡ�������');return
        callback={'ͬ���̼�����':self.sync_ota_mirror,'������':self.check_update,'�������':self.check,'׼�� Parquet ����':self.prepare,'׼�������ģ��':self.prepare_browser,'��װ������������':self.deps}.get(self.task_name)
        if callback:callback()
    def request(self,key,fn):
        why=self.control_rules().get(key,'��ȴ���ǰ��������' if self.busy else '')
        if why:self.status.set(why);return
        fn()
    def control_rules(self):
        snapshot=self.snapshot if self.action_known else {'components':[]}
        try:software=bool(self.release and R.update_available(self.release))
        except Exception:software=False
        source_row=next((r for r in snapshot.get('components',[]) if r['component']=='source'),{})
        source=bool(self.latest_sha and (not self.latest_sha.startswith(str(source_row.get('installed','unknown'))) or source_row.get('state')!='VERIFIED'))
        rules=P.manager(snapshot,self.busy,self.checking,software,source)
        # A failed restart/mirror step must remain retryable even after source files are current.
        rules['coordinated']=rules['cleanup'] or ('���ȼ����ʽԴ��汾' if not self.latest_sha else '')
        root=Path(self.path.get())
        rules['copy_url']='���ȼ�鱾�� / ����ȡ�õ�ַ' if not self.public else ''
        rules['copy_token']='������Դ��������' if not (root/'private/read-token.txt').is_file() else ''
        enabled=(root/'private/compute-token.txt').is_file()
        rules['copy_compute']='Զ��������δ����' if not enabled else ''
        rules['disable_compute']='��ȴ���ǰ��������' if self.busy else '' if enabled else 'Զ�������ѽ���'
        if self.busy:
            for key in ('copy_token','copy_compute','choose','compute','operation'):rules[key]='��ȴ���ǰ��������'
        if (root/'runtime/main.py').is_file():rules['bootstrap']=rules['offline']
        return rules
    def update_controls(self):
        if not hasattr(self,'availability'):return
        rules=self.control_rules()
        N.apply_state(self.refresh_box,'disabled' if self.busy else 'readonly')
        for button in self.buttons:
            if button.winfo_exists():__import__('native_controls').apply_state(button,'disabled' if rules.get(getattr(button,'_action_key','operation'),'��ȴ���ǰ��������' if self.busy else '') else 'normal')
        for field in (self.path_entry,self.pybox):N.apply_state(field,'disabled' if self.busy or self.jobs else 'normal')
        for field in getattr(self,'parameter_fields',[]):N.apply_state(field,'disabled' if self.busy else 'normal')
        N.set_value(self.availability,rules.get('start') or ('������δ���еķ��񣻲����Զ����� Funnel��'))
        show_hint=rules.get('start')!='������ȫ������'
        if show_hint and not self.service_hint.winfo_manager():self.service_hint.pack(fill='x',pady=(5,0))
        elif not show_hint and self.service_hint.winfo_manager():self.service_hint.pack_forget()
        N.set_value(self.compute_text,'Զ������������' if (Path(self.path.get())/'private/compute-token.txt').is_file() else 'Զ������δ����')
        N.set_value(self.update_info,'��������'+(R.version_label(self.release) if self.release else '�����Ѻ������')+'\n����Դ�룺'+(self.latest_sha[:12] if self.latest_sha else '�����Ѻ������'))
    def verify_device(self):
        self.refresh_status()
    def device_settings(self):
        if self.busy:return
        root=Path(self.path.get()).resolve();cfg=C.read_json(root/'private/manager-settings.json',{})
        dialog=tk.Toplevel(self.w);dialog.title('�豸����ַ');dialog.transient(self.w);dialog.resizable(True,False)
        ttk.Label(dialog,text='��д����̨���Կɷ��ʵ��豸��ҳ��ַ��ֻ���汾����ɨ�������豸��',wraplength=520).pack(padx=18,pady=14)
        ttk.Label(dialog,text='�豸��ҳ��ַ').pack(anchor='w',padx=18)
        value=tk.StringVar(value=cfg.get('device_url','http://192.168.10.1'));entry=ttk.Entry(dialog,textvariable=value,width=52);entry.pack(fill='x',padx=18,pady=8)
        def save():
            try:url=P.device_origin(value.get())
            except ValueError as error:messagebox.showerror('�豸��ַ',str(error),parent=dialog);return
            # Preserve settings written while this dialog was open.
            current=C.read_json(root/'private/manager-settings.json',{});current['device_url']=url;C.atom(root/'private/manager-settings.json',json.dumps(current).encode())
            dialog.destroy();self.status_epoch+=1;self.checking=False;self.refresh_status()
        row=ttk.Frame(dialog);row.pack(fill='x',padx=18,pady=(4,14));ttk.Button(row,text='ȡ��',command=dialog.destroy).pack(side='right');ttk.Button(row,text='���沢����',command=save).pack(side='right',padx=8)
        dialog.bind('<Escape>',lambda e:dialog.destroy());dialog.grab_set();entry.focus_set()
    def validate(self,need_python=True,need_project=True):
        root=Path(self.path.get()).resolve()
        if need_project and (not (root/'tools/share_vm.py').is_file() or not (root/'runtime/main.py').is_file()):raise RuntimeError('��ѡ�� FluxScope-Hub ��Ŀ��Ŀ¼��')
        if need_python and not Path(self.py.get()).is_file():raise RuntimeError('��ѡ������ Conda �����е� python.exe��')
        self.root=root
        if need_python:C.atom(root/'private/manager-settings.json',json.dumps(dict(C.read_json(root/'private/manager-settings.json',{}),python=self.py.get())).encode())
        return root
    def open_directory(self,path):
        try:R.open_folder(path)
        except Exception as e:messagebox.showinfo('Ŀ¼',str(e))
    def choose_root(self):
        if self.busy or self.jobs:return
        p=filedialog.askdirectory()
        if p:self.path.set(p)
    def choose_python(self):
        if self.busy or self.jobs:return
        p=filedialog.askopenfilename(filetypes=[('Python','python.exe'),('All','*.*')])
        if p:self.py.set(p)
    def note(self,s):self.events.put(('log',str(s)))
    def action(self,name,fn,need_python=True,need_project=True):
        if self.busy:return
        try:self.validate(need_python,need_project)
        except Exception as e:messagebox.showerror('����',str(e));return
        self.busy=True;self.status.set(name+'��');[b.configure(state='disabled') for b in self.buttons]
        if hasattr(self,'status_epoch'):
            self.status_epoch+=1;self.checking=False;self.checking_epoch=None;self.verified_snapshot=None;self.action_known=False;self.progress.start(12)
            self.update_controls()
        py=self.py.get();root=self.root
        self.task_name=name;self.task_context=str(root);identity=self.task_panel.begin(name,self.retry_operation if name in ('ͬ���̼�����','������','�������','׼�� Parquet ����','׼�������ģ��','��װ������������') else None)
        notify=name not in ('������','�������') and '--smoke-online' not in sys.argv
        def worker():
            phase=diagnostics.ACTION_PHASES.get(name,'operation')
            diagnostics.emit(root,self.identity,phase,'OPERATION_STARTED')
            try:
                with F.reporting(lambda *args:self.events.put(('task_progress',(identity,*args)))):
                    result=fn(root,py)
                    if name in ('��������','��������'):
                        F.stage('�ȴ���Դ�������������');deadline=time.monotonic()+60
                        while True:
                            snapshot=S.collect(root);rows={r['component']:r for r in snapshot['components']}
                            states=[rows.get(role,{}).get('state') for role in ('resource','inference')]
                            if all(state in P.LIVE for state in states):
                                self.events.put(('verified_snapshot',(str(root),self.status_epoch,snapshot)))
                                result='��'.join(S.LABELS[role]+'��'+S.STATES.get(rows[role]['state'],rows[role]['state']) for role in ('resource','inference'));break
                            if any(state in ('WRONG_PROJECT','WRONG_SERVICE') for state in states):raise RuntimeError('�˿�����������Ŀ���������Ŀ¼�Ͷ˿�����')
                            if time.monotonic()>deadline:raise RuntimeError('����ȴ�������ʱ����鿴�����־��ˢ�º��飻δ�Զ�ֹͣ�������ĺ�̨')
                            time.sleep(.5)
                output=result.path if isinstance(result,F.Result) else None
                text=result.message if isinstance(result,F.Result) else result if isinstance(result,str) else name+'��ɣ����ڲ�����¼�������־�鿴���顣'
                diagnostics.emit(root,self.identity,phase,'OPERATION_OK');self.events.put(('task_result',(identity,True,text,notify,output)));self.events.put(('done',text))
            except Exception as e:
                fields=diagnostics.exception_fields(e)
                diagnostics.emit(root,self.identity,phase,'OPERATION_FAILED',**fields)
                self.events.put(('task_result',(identity,False,name+'ʧ�ܣ�'+str(e)+'����鿴�����־�����ԡ�','--smoke-online' not in sys.argv)));self.events.put(('done',name+'ʧ�ܣ�'+str(e)));self.note('ERROR '+type(e).__name__+': '+str(e)+' ['+fields['error_site']+']')
        threading.Thread(target=worker,daemon=True).start()
    def spawn(self,key,root,py,args,port):
        if key in self.jobs and self.jobs[key].poll() is None:
            self.note(key+' already starting/running');return
        if C.project_service_running(root,args[0]):
            self.note(key+' ���ں�̨���У���ֱ�Ӳ鿴״̬��ֹͣ����');return
        if C.port_open(port):
            self.note(f'HUB_PORT_{port}: ���з������������ر�δ֪���̡�');return
        log=C.service_log(root,key);offset=log.stat().st_size if log.is_file() else 0
        p=C.background_service(root,key,py,args)
        self.jobs[key]=p
        def stream():
            with log.open(encoding='utf-8',errors='replace') as output:
                output.seek(offset)
                while True:
                    line=output.readline()
                    if line:
                        if 'Device read token' not in line:self.note(key+' | '+line.rstrip())
                    elif p.poll() is not None:break
                    else:time.sleep(.25)
            self.note(key+' exit '+str(p.wait()))
        threading.Thread(target=stream,daemon=True).start()
    def start_impl(self,root,py):
        cfg=C.read_json(root/'runtime/config/catalog.json',{})
        if not cfg.get('datasets'):
            archive=root/'SOC_View.zip'
            if not archive.is_file():raise RuntimeError('δ�Ǽ����ݣ����ȵ��� SOC_View.zip')
            self.run(root,py,['tools/import_local_archive.py',str(archive)],1800)
        cfg=C.network(root)
        self.spawn('��Դ',root,py,['tools/share_vm.py','--host',cfg['resource_host'],'--port',str(cfg['resource_port'])],cfg['resource_port']);self.spawn('����',root,py,['runtime/main.py','serve','--no-browser','--port',str(cfg['inference_port'])],cfg['inference_port'])
        self.note('�����ں�̨�������У��رմ��ڿɼ���ʹ�á���Դ����׼���ڼ������δ������')
    def start_all(self):self.action('��������',self.start_impl)
    def stop_impl(self,root,py):
        # Stop our children, then exact known entry points in this project only.
        for key,p in list(self.jobs.items()):
            if p.poll() is None:
                import psutil
                parent=psutil.Process(p.pid)
                children=parent.children(recursive=True)
                for child in children:
                    try:child.terminate()
                    except psutil.NoSuchProcess:pass
                p.terminate()
                try:p.wait(timeout=8)
                except subprocess.TimeoutExpired:p.kill();p.wait()
                _,alive=psutil.wait_procs(children,timeout=3)
                for child in alive:
                    try:child.kill()
                    except psutil.NoSuchProcess:pass
            self.jobs.pop(key,None)
        self.note('ֹͣ��ȷ�����ڵ�ǰ��Ŀ�ĺ�̨����'+str(C.stop_project_listeners(root)))
        if C.services_open(root):raise RuntimeError('�˿��Ա���������ռ�ã�δֹͣδ֪���̡����������е���Դ / �����˿ڡ�')
    def stop_all(self):
        if messagebox.askyesno('ֹͣ����','ȷ���ѽ������������أ���ֹͣ����Ŀȫ����̨���񲢹رձ���Ŀ Funnel ӳ�䡣��������� Tailscale �ͻ��˱�����'):self.action('ֹͣ����',self.stop_all_impl,False)
    def stop_all_impl(self,root,py):
        error=None
        try:
            if C.disable_project_funnel(root):self.public='';self.note('����Ŀ Funnel �ѹرա�')
        except Exception as e:error=e
        self.stop_impl(root,py)
        if error:raise RuntimeError('���ط�����ֹͣ��Funnel δȷ�Ϲرգ�'+str(error))
    def clear_old(self):
        if messagebox.askyesno('�����ɷ���','ȷ���ѽ������������أ���ֹͣ��ڽű����ڵ�ǰ��Ŀ�ĺ�̨���̡�'):
            def fn(r,p):
                self.stop_impl(r,p);self.note('��ֹͣ����Ŀ���� '+str(C.stop_project_listeners(r)))
                if C.services_open(r):self.note('�˿��Ա�δ֪�򲻿�ֹͣ�ĳ���ռ�á�')
            self.action('�����ɷ���',fn,False)
    def restart(self):
        if messagebox.askyesno('����','ȷ���ѽ������������أ�'):
            def fn(r,p):self.stop_impl(r,p);self.start_impl(r,p)
            self.action('��������',fn)
    def run(self,r,p,args,timeout=600):
        F.stage('����ִ�� '+Path(args[0]).name+'����ϸ����������־');code,out=C.command(p,args,r,timeout);self.note(out)
        if code:raise RuntimeError('�����˳����� '+str(code))
    def check(self):
        def fn(r,p):
            local=C.probe(C.local_url(r)+'/health',timeout=3)
            if local.get('status')!=200 or local.get('body',{}).get('service')!='FluxScope resource gateway':raise RuntimeError('������Դ���񽡿����ʧ�ܡ�')
            snapshot=S.collect(r,public=True);self.events.put(('verified_snapshot',(str(r),getattr(self,'status_epoch',0),snapshot)))
            for row in snapshot['components']:self.note(S.LABELS[row['component']]+'��'+S.STATES.get(row['state'],row['state']))
            _,self.public=C.tailscale(r)
            auth=C.token(r)
            for phase,url in [('local_catalog',C.local_url(r)),('public_catalog',self.public)]:
                result=C.probe(url+'/api/resources?group=summary',auth)
                diagnostics.emit(r,self.identity,phase,'OK' if result.get('status')==200 else 'HTTP_ERROR',status=result.get('status',0))
                if result.get('status')!=200:raise RuntimeError('��Դ���ʼ��ʧ�ܣ�'+phase)
        self.action('�������',fn,False)
    def enable(self):
        if not messagebox.askyesno('��������','ֻ���������еĴ�������Դ�˿ڣ�ȷ�����ã�'):return
        def fn(r,p):
            self.public=C.set_funnel(r,True);self.note('Funnel �ѿ��� / ���¡�')
        self.action('���� Funnel',fn,False)
    def disable_funnel(self):
        if not messagebox.askyesno('�ر� Funnel','�رձ���Ŀ������ڣ����ط���������С�ȷ�Ϲرգ�'):return
        def fn(r,p):
            if I.compare(r,'resource',C.probe(C.local_url(r)+'/health',timeout=2))=='WRONG_PROJECT':raise RuntimeError('��Դ�˿�����������Ŀ��δ�ر��乫��ӳ�䡣')
            C.set_funnel(r,False);self.public='';self.note('�����ѹرգ����ط�������')
        self.action('�ر� Funnel',fn,False)
    def copy_url(self):
        try:
            if not self.public:raise RuntimeError('���ȵ��������ϻ�ȡ��ַ')
            self.w.clipboard_clear();self.w.clipboard_append(self.public);self.status.set('������ַ�Ѹ���')
        except Exception as e:messagebox.showerror('����',str(e))
    def copy_token(self):
        try:self.validate(False);v=C.token(self.root);self.w.clipboard_clear();self.w.clipboard_append(v);self.status.set('�����Ѹ��ƣ����𹫿���')
        except Exception as e:messagebox.showerror('����',str(e))
    def offline(self):
        root=getattr(self,'root',C.ROOT)
        if C.services_open(root) or any(p.poll() is None for p in self.jobs.values()) or C.project_services(root):raise RuntimeError('����ֹͣ��������׼������')
    def import_zip(self):
        path=filedialog.askopenfilename(filetypes=[('ZIP','*.zip')])
        if path:
            def fn(r,p):
                self.offline();self.run(r,p,['tools/import_local_archive.py',path],1800)
                cfg=C.read_json(r/'runtime/config/catalog.json',{})
                return '��Դ������ɣ���ǰĿ¼��'+str(len(cfg.get('datasets',[])))+'�����ݡ�'+str(len(cfg.get('models',[])))+'��ģ�͡�'+str(len(cfg.get('weights',[])))+'��Ȩ�ء�'
            self.action('������Դ',fn)
    def prepare(self):
        if not messagebox.askyesno('׼��ѹ������','�ڶ������滷����У�鲢ת�����ݣ�ȱ������ʱֻ��װ�� private/parquet-env������Ķ�ѵ��������������'):return
        def fn(r,p):
            self.offline();helper=self.cache_environment(r,p)
            self.run(r,str(helper),['tools/prepare_cache.py'],1800)
            report=C.read_json(r/'runtime/library/hub_parquet/report.json',{})
            return '���ݻ���׼����ɣ��Ѽ�� '+str(report.get('total','��'))+' ����� Parquet '+str(report.get('preferred_parquet','��'))+' �'
        self.action('׼�� Parquet ����',fn)
    def prepare_browser(self):
        if not messagebox.askyesno('׼�������ģ��','׼���ѵǼǵļ��� GRU / SOHUDA��ʹ���������� Python ���������޸�ԭȨ�ء�����ֹͣ���񡣼�����'):return
        legacy=messagebox.askyesno('��Ȩ�ظ�ʽ','�����ȫȨ�ض�ȡʧ�ܣ��Ƿ�������ȡ��ȷ�Ͽ��ŵľ� PyTorch checkpoint��İ����Դ��ѡ���')
        def fn(r,p):
            self.offline();self.run(r,p,['tools/browser_assets.py']+(['--trusted-legacy'] if legacy else []),7200)
        self.action('׼�������ģ��',fn)
    def cache_environment(self,r,p):
        helper=r/'private/parquet-env/Scripts/python.exe'
        if not helper.is_file():self.run(r,p,['-m','venv',str(helper.parents[1])],120)
        code,_=C.command(str(helper),['-c','import pandas,pyarrow,psutil'],r,30)
        if code:self.run(r,str(helper),['-m','pip','install','pandas','pyarrow','psutil'],900)
        return helper
    def deps(self):
        if messagebox.askyesno('��װ������������','���� private/parquet-env ��װ�������������޸�ѵ��������������'):
            self.action('��װ������������',lambda r,p:self.cache_environment(r,p))
    def clean(self):
        if messagebox.askyesno('����ά��','���������۵� v1 Parquet ���棬��ɾ��ԭʼ���ݻ�ǰ���棿'):
            def fn(r,p):
                self.offline();size=C.cleanup_cache(r)[0]
                return f'�ɻ���������ɣ��ͷ� {size/1024**2:.2f} MiB��ԭʼ���ݺ͵�ǰ���汣����'
            self.action('�����ɻ���',fn,False)
    def rotate(self):
        if messagebox.askyesno('��������','ֹͣ��Դ��������������ƣ�ʹ�þɹ�����Դ���Ƶ��豸��Ҫ���±������ã������ͻ��������ڷ��ʹ����зֱ������ȷ�ϣ�'):
            def fn(r,p):self.offline();C.rotate(r);self.note('�����Ѹ��£��븴�Ʋ��������� ESP32��')
            self.action('��������',fn,False)
    def enable_compute(self):
        if messagebox.askyesno('Զ������','ֻ����Զ��ѡ�񱾻��ѵǼǵĿ���ģ�ͺ�Ȩ�ز����У�Funnel Ϊ������ڣ����ö����������ƣ�����ȷ�����еǼ�Ȩ�ؿ��š�'):
            def fn(r,p):
                C.enable_compute(r);self.note('Զ�����������ã����ƶ������Ƶ��ƶ�����ҳ��')
            self.action('����Զ������',fn,False)
    def copy_compute(self):
        try:
            self.validate(False);v=(self.root/'private/compute-token.txt').read_text(encoding='ascii').strip();self.w.clipboard_clear();self.w.clipboard_append(v);self.status.set('���������Ѹ��ƣ����𹫿�')
        except Exception as e:messagebox.showerror('��������',str(e))
    def disable_compute(self):
        if messagebox.askyesno('����Զ������','�رպ󲻽���Զ��������ѯ���ѿ�ʼ���������ڱ��ع۲�ֹ̨ͣ��ȷ�ϣ�'):
            def fn(r,p):
                (r/'private/compute-token.txt').unlink(missing_ok=True);self.note('Զ�������ѽ���')
            self.action('����Զ������',fn,False)
    def sync_ota_mirror(self):
        def fn(r,p):
            if not (r/'tools/ota_mirror.py').is_file():
                raise RuntimeError('���Ȳ���֧�ֹ̼�����ķ���Դ��')
            def reader(url,limit):
                with R.request(url,timeout=60) as response:data=response.read(limit+1)
                if not 0<len(data)<=limit:raise ValueError('OTA_MIRROR_SIZE')
                return data
            F.preflight(r/'private'/'ota-mirror',64*1024**2);F.stage('�����ʽ�̼��汾')
            tag=ota_mirror.sync(r/'private'/'ota-mirror',reader,progress=lambda text:F.stage(text))
            verified=ota_mirror.inspect_local(r/'private'/'ota-mirror')
            if verified!=tag:raise RuntimeError('��������汾��һ��')
            self.note(tag)
            self.note('��ͬ����ʽ�̼������豸�����Զ�����֤ǩ���� SHA256��')
            return '���ع̼������Ѿ�����V'+tag[7:]+'\nǩ���� SHA256 У��ͨ�����˲���δ��¼ ESP32��'
        self.action('ͬ���̼�����',fn,False)
    def coordinated_update(self):
        try:
            self.validate();review=U.plan(self.root,self.latest_sha,self.snapshot)
        except Exception as error:messagebox.showerror('���ϸ���',str(error));return
        dialog=tk.Toplevel(self.w);dialog.title('���ϸ���');dialog.transient(self.w);dialog.minsize(480,320);dialog.geometry('700x560')
        body=ttk.Frame(dialog,padding=18);body.pack(fill='both',expand=True)
        # Keep both decisions reachable when fonts grow or the review is resized.
        actions=ttk.Frame(body);actions.pack(side='bottom',fill='x',pady=(12,0))
        ttk.Label(body,text='������̼�����',font=('Microsoft YaHei UI',14,'bold')).pack(anchor='w')
        details='Ŀ��Դ�룺'+review['revision']+'\n\n'+'\n'.join(review['steps'])+'\n\n�豸�̼����豸��ҳ�ֶ����¡�'
        content=ttk.Frame(body);content.pack(fill='both',expand=True,pady=(14,0))
        text=tk.Text(content,wrap='word',height=12,width=56,font=('Microsoft YaHei UI',11),relief='flat',borderwidth=0,background=self.log.cget('background'),foreground=self.log.cget('foreground'))
        scrollbar=ttk.Scrollbar(content,orient='vertical',command=text.yview);scrollbar.pack(side='right',fill='y');text.configure(yscrollcommand=scrollbar.set);text.pack(side='left',fill='both',expand=True)
        text.insert('1.0',details);text.configure(state='disabled')
        def begin():
            dialog.destroy()
            def work(root,py):
                def reader(url,limit):
                    with R.request(url,timeout=60) as response:data=response.read(limit+1)
                    if not 0<len(data)<=limit:raise ValueError('OTA_MIRROR_SIZE')
                    return data
                def progress(text):self.note(text);F.stage(text)
                workflow=U.Workflow(root,review['revision'],stop=lambda:self.stop_impl(root,py),start=lambda:self.start_impl(root,py),reader=reader,note=progress)
                result=workflow.run();self.note('ʵ�ʷ��������ǩ�������Ѻ��飺'+result['mirror'])
                return '���ϸ�����ɣ�Դ�� '+review['revision'][:12]+'��ǩ���̼����� V'+result['mirror'][7:]+'���豸���������ֶ�ȷ�� OTA��'
            self.action('���ϸ���',work)
        decisions=[ttk.Button(actions,text='��ʼ���ϸ���',command=begin,style='Accent.TButton'),ttk.Button(actions,text='ȡ��',command=dialog.destroy)]
        arrangement=[None]
        def arrange_decisions(event=None):
            stacked=sum(b.winfo_reqwidth() for b in decisions)+12>actions.winfo_width()
            if arrangement[0]==stacked:return
            arrangement[0]=stacked
            for b in decisions:b.pack_forget()
            for i,b in enumerate(decisions):b.pack(side='top' if stacked else 'left',fill='x' if stacked else 'none',pady=(0,8 if stacked and i==0 else 0),padx=(0,12 if not stacked and i==0 else 0))
        actions.bind('<Configure>',arrange_decisions);actions.after_idle(arrange_decisions)
        dialog.bind('<Escape>',lambda event:dialog.destroy())

    def open_device_ota(self):
        try:
            self.validate(False)
            report=C.read_json(self.root/'private/update-workflow.json',{})
            if report.get('state')!='complete' or report.get('revision')!=I.revision(self.root) or I.source_integrity(self.root)!='VERIFIED':raise ValueError('����������ϸ��²�����ʵ�ʷ���')
            for role,inference in (('resource',False),('inference',True)):
                if I.compare(self.root,role,C.probe(C.local_url(self.root,inference)+'/health',timeout=2))!='CURRENT':raise ValueError('ʵ�ʷ�������ѱ仯�������º������ϸ���')
            if ota_mirror.inspect_local(self.root/'private/ota-mirror')!=report.get('mirror'):raise ValueError('�̼������ѱ仯��������ͬ������')
            cfg=C.read_json(self.root/'private/manager-settings.json',{})
            webbrowser.open(P.device_origin(cfg.get('device_url','http://192.168.10.1'))+'/network.html#ota')
        except Exception as error:messagebox.showerror('�豸����',str(error))

    def check_update(self):
        def fn(r,p):
            self.release=None;self.latest_sha=''
            errors=[]
            try:
                self.release=R.component_release('manager');self.note('������������ '+R.version_label()+' / ���� '+R.version_label(self.release)+(' �� �п��ø���' if R.update_available(self.release) else ' �� �������'))
            except Exception as e:errors.append('������'+str(e))
            try:
                self.latest_sha=R.source_release();self.note('����Դ�뷢�� '+self.latest_sha[:8]+' / ����Դ�� '+((r/'private/installed-commit.txt').read_text().strip() if (r/'private/installed-commit.txt').is_file() else 'δ֪'))
            except Exception as e:errors.append('Դ�룺'+str(e))
            if errors:raise RuntimeError('���ּ��ʧ�ܣ�'+'��'.join(errors))
            return '��������'+R.version_label(self.release)+('���п��ø���' if R.update_available(self.release) else '���������')+'������Դ�룺'+self.latest_sha[:12]
        self.action('������',fn,False)
    def apply_update(self):
        if not self.latest_sha:messagebox.showinfo('����','���ȼ�����');return
        installed=self.root/'private/installed-commit.txt'
        if installed.is_file() and installed.read_text(encoding='ascii').strip()==self.latest_sha and I.source_integrity(self.root)=='VERIFIED':
            self.note('Դ�����ǵ�ǰ�����汾���ļ�У��ͨ����');self.status.set('Դ�����ǵ�ǰ�汾');return
        if messagebox.askyesno('����','ȷ��ֹͣ�����ͬ��Դ�룿���ļ������ݣ�����ʵ�����ݡ����ƺ����á�'):
            def fn(r,p):
                self.offline();F.preflight(r/'private/updates',256*1024**2);F.stage('���ز�У�����Դ��');b,n=C.update(r,self.latest_sha)
                return f'����Դ���Ѹ����� {self.latest_sha[:12]}���滻 {n} ���ļ���\n���ݣ�{b}\n���񱣳�ֹͣ���ɵ������ȫ����'
            self.action('Ӧ�ø���',fn,False)
    def update_self(self):
        if not self.release:messagebox.showinfo('����','���ȼ�����');return
        if not R.update_available(self.release):messagebox.showinfo('����','���������Ǹ÷����汾');return
        if messagebox.askyesno('��������','ֹͣ�������±� EXE �������������ɰ潫������'):
            def fn(r,p):self.offline();R.start_update(self.release,'FluxScope-Manager.exe');self.events.put(('exit',''))
            self.action('��������',fn,False)
    def recent(self):
        m=C.read_json(self.root/'private/service-metrics.json',{})
        for row in m.get('recent',[]):self.note(time.strftime('%H:%M:%S',time.localtime(row['time']))+' | '+str(row))
    def export_log(self):
        p=filedialog.asksaveasfilename(initialfile='FluxScope-diagnostics.zip',defaultextension='.zip',filetypes=[('ZIP','*.zip')])
        if p:
            self.action('������ϰ�',lambda r,py:(S.export(r,p,S.collect(r)),F.Result('��ϰ�������ɣ�'+p,p))[1],False,False)
    def status_details(self,event=None):
        selected=self.system_table.selection()
        if not selected:return
        key=selected[0];row=next((r for r in self.snapshot.get('components',[]) if r['component']==key),None)
        if row is None:return
        dialog=tk.Toplevel(self.w);dialog.title(S.LABELS[row['component']]);dialog.geometry('680x300');dialog.transient(self.w)
        text=tk.Text(dialog,wrap='word',height=8,font=('Consolas',10));text.pack(fill='both',expand=True,padx=14,pady=14)
        content=json.dumps(row,ensure_ascii=False,indent=2);text.insert('1.0',content);text.configure(state='disabled')
        ttk.Button(dialog,text='��������',command=lambda:(dialog.clipboard_clear(),dialog.clipboard_append(content),self.status.set('�����Ѹ���'))).pack(side='left',padx=14,pady=(0,12))
        dialog.bind('<Escape>',lambda e:dialog.destroy())
    def refresh_status(self):
        if self.checking or self.busy:return
        self.next_check=float('inf')
        try:root=Path(self.path.get()).resolve()
        except (OSError,ValueError):self.metrics.set('��ĿĿ¼��Ч');return
        epoch=self.status_epoch;self.checking=True;self.checking_epoch=epoch
        def work():
            try:self.events.put(('snapshot',(str(root),epoch,S.collect(root))))
            except Exception as error:self.events.put(('status_error',(epoch,type(error).__name__)))
            finally:self.events.put(('status_finished',epoch))
        threading.Thread(target=work,daemon=True).start();self.update_controls()
    def accept_snapshot(self,root,snapshot):
        if not self.busy and not self.last_result:self.status.set('���״̬�Ѻ���')
        previous={r['component']:r for r in self.snapshot.get('components',[])} if self.snapshot_root==root else {}
        for row in snapshot.get('components',[]):
            if row['component']=='esp32' and row['installed']=='unknown':
                old=previous.get('esp32',{});row['last_version']=old.get('last_version') or (old.get('installed') if old.get('installed')!='unknown' else None)
        self.snapshot=snapshot;self.snapshot_root=root;self.action_known=not snapshot.get('check_failed',False)
        selected=self.system_table.selection();focus=selected[0] if selected else None;y=self.system_table.yview()
        for child in self.system_table.get_children():self.system_table.delete(child)
        for row in snapshot.get('components',[]):
            installed=S.STATES.get(row['installed'],row['installed']) if row['installed']!='unknown' else '��';running=row['running'] if row['running']!='unknown' else '��';state=S.STATES.get(row['state'],row['state'])
            self.system_table.insert('','end',iid=row['component'],values=(S.LABELS[row['component']],installed,running,state),tags=('healthy' if row['state'] in ('CURRENT','CONNECTED','COMPLETE','VERIFIED') else 'attention' if row['state'] in ('FAILED','WRONG_PROJECT','WRONG_SERVICE','INVALID_HEALTH','RESTART_REQUIRED','MODIFIED') else '',))
        if focus and self.system_table.exists(focus):self.system_table.selection_set(focus);self.system_table.focus(focus)
        if y:self.system_table.yview_moveto(y[0])
        self.metrics.set('������� '+time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(snapshot['checked'])))
        names={'resource':'��Դ����','inference':'��������'}
        summary=[]
        for role,title in names.items():
            row=next((r for r in snapshot['components'] if r['component']==role),{})
            state=row.get('state','NOT_CHECKED');summary.append(title+'��'+('��������' if state=='CURRENT' else S.STATES.get(state,'��δ����')))
        self.service_summary.set(' �� '.join(summary))
        by={r['component']:r for r in snapshot.get('components',[])}
        f=by.get('funnel',{})
        if snapshot.get('public_checked'):self.last_public=(root,snapshot['checked'],S.STATES.get(f.get('state'),'���ʧ��'))
        text=S.STATES.get(f.get('state'),'��δ����')
        if self.last_public and self.last_public[0]==root:text+='\n�ϴι������� '+time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(self.last_public[1]))+' �� '+self.last_public[2]
        self.funnel_text.set(text)
        ota=by.get('ota',{});self.mirror_text.set(str(ota.get('installed','��'))+' �� '+S.STATES.get(ota.get('state'),'δ����'))
        dev=by.get('esp32',{});last='���ϴμ�¼ '+dev['last_version']+'���ѹ��ڣ�' if dev.get('last_version') else ''
        self.device_text.set(dev.get('target','http://192.168.10.1')+' �� '+S.STATES.get(dev.get('state'),'δ����')+last)
        self.update_controls()
    def clear_log(self):
        self.log.configure(state='normal');self.log.delete('1.0','end');self.log.configure(state='disabled')
    def tick(self):
        while True:
            try:k,v=self.events.get_nowait()
            except queue.Empty:break
            if k=='task_progress':self.task_panel.update(*v);continue
            if k=='task_result':self.task_panel.finish(*v);continue
            if k=='python':self.py.set(v);continue
            if k=='exit':self.w.destroy();return
            if k=='status_finished':
                if v==self.checking_epoch:self.checking=False;self.checking_epoch=None;self.next_check=RP.deadline(time.monotonic(),self.refresh_seconds)
                continue
            if k=='status_error':
                if v[0]==self.status_epoch:self.action_known=False;self.metrics.set('���κ���ʧ�ܣ�'+v[1]);self.service_summary.set('��ǰ״̬δ���飬���ֶ�ˢ�£�����������ϴν����')
                continue
            if k=='verified_snapshot':
                if v[1]==self.status_epoch:self.verified_snapshot=v
                continue
            if k=='snapshot':
                root,epoch,snapshot=v
                if epoch!=self.status_epoch or self.busy or Path(root)!=Path(self.path.get()).resolve():continue
                self.accept_snapshot(root,snapshot);continue
            v=R.display_message(v)
            if k=='done':
                self.busy=False;self.status.set(F.summary(v));self.progress.stop();self.action_known=False;self.next_check=0;self.last_result=v
                if self.verified_snapshot:
                    root,epoch,snapshot=self.verified_snapshot;self.verified_snapshot=None
                    if epoch==self.status_epoch and Path(root)==Path(self.path.get()).resolve():self.accept_snapshot(root,snapshot);self.next_check=RP.deadline(time.monotonic(),self.refresh_seconds)
            else:
                self.log.configure(state='normal');self.log.insert('end',R.dated(v)+'\n')
                if int(self.log.index('end-1c').split('.')[0])>2000:self.log.delete('1.0','201.0')
                self.log.see('end');self.log.configure(state='disabled')
        for k,p in list(self.jobs.items()):
            if p.poll() is not None:self.jobs.pop(k,None)
        N.apply_state(self.path_entry,'disabled' if self.busy or self.jobs else 'normal');N.apply_state(self.pybox,'disabled' if self.busy or self.jobs else 'normal')
        if time.monotonic()>=self.next_check:
            self.next_check=RP.deadline(time.monotonic(),self.refresh_seconds);self.refresh_status()
        r=C.read_json(self.root/'runtime/library/hub_parquet/report.json',{})
        N.set_value(self.cache,f"�Ѽ������ {r.get('total','��')} ����� Parquet {r.get('preferred_parquet','��')} ��\nԭʼ��С {r.get('original_bytes',0)/1024**2:.2f} MiB�����ȸ�ʽ {r.get('preferred_bytes',0)/1024**2:.2f} MiB\nת��״̬��{dict(__import__('collections').Counter(x.get('reason','unknown') for x in r.get('datasets',[])))}\n����ʣ�ࣺ{C.shutil.disk_usage(self.root if self.root.exists() else Path.home()).free/1024**3:.1f} GiB")
        self.update_controls();self.w.after(500,self.tick)
    def close(self):
        if self.busy:messagebox.showinfo('������','���ȵȴ���ǰ����������');return
        if messagebox.askyesno('�رչ�����','���رմ��ڣ���̨������ Funnel �������С�Ҫȫ��ֹͣ�����ȵ��ֹͣ����ȷ�Ϲرմ��ڣ�'):self.w.destroy()

def main():
    if R.special_mode():return
    if sys.argv[1:]==['--enable-compute']:
        C.enable_compute(C.ROOT);return
    D.start('manager')
    if os.name=='nt':
        dll=ctypes.WinDLL('kernel32',use_last_error=True);dll.CreateMutexW.restype=ctypes.c_void_p
        name='Local\\FluxScopeManagerHub4'+(str(os.getpid()) if any(x in sys.argv for x in ('--smoke','--smoke-online','--maintenance-smoke','--coordinated-smoke','--access-smoke')) else '')
        mutex=dll.CreateMutexW(None,False,name)
        if ctypes.get_last_error()==183:
            ctypes.windll.user32.MessageBoxW(None,'�������Ѿ����С�','FluxScope',0x40);return
    w=tk.Tk();w.withdraw();manager=Manager(w)
    native_paint.reveal(w,lambda:R.confirm_update(w))
    if '--coordinated-smoke' in sys.argv:
        import coordinated_smoke
        coordinated_smoke.schedule(w,manager)
    elif '--maintenance-smoke' in sys.argv:
        import maintenance_smoke
        manager.path.set(str(Path.cwd()));manager.tabs.select(manager.diagnostic_tab);w.geometry('850x680')
        maintenance_smoke.schedule(w,next(b for b in manager.buttons if b.cget('text')=='������ϰ�'),'manager',lambda:manager.status.get()+' '+manager.log.get('1.0','end'),lambda:not manager.busy)
    elif '--smoke-online' in sys.argv:
        manager.path.set(str(Path.cwd()))
        deadline=time.monotonic()+120;started=False
        def smoke():
            nonlocal started
            if not started:
                try:
                    w.geometry('850x680');manager.tabs.select(manager.maintenance_tab);w.update_idletasks()
                    assert manager.check_button.cget('text')=='������'
                    assert manager.check_button.winfo_width()>=manager.check_button.winfo_reqwidth()
                    assert manager.check_button.winfo_rootx()+manager.check_button.winfo_width()<=w.winfo_rootx()+w.winfo_width()
                    assert all('github' not in str(b.cget('text')).lower() for b in manager.buttons)
                except Exception as e:
                    Path(sys.argv[sys.argv.index('--smoke-online')+1]).write_text('FAIL: '+str(e),encoding='utf-8');w.destroy();return
                started=True;manager.check_button.invoke();w.after(150,smoke);return
            if manager.busy and time.monotonic()<deadline:w.after(150,smoke);return
            result='PASS: manager live update button and compact layout' if manager.release and manager.latest_sha and not manager.busy and 'github' not in (manager.log.get('1.0','end')+manager.status.get()).lower() else 'FAIL: '+manager.status.get()
            Path(sys.argv[sys.argv.index('--smoke-online')+1]).write_text(result,encoding='utf-8');w.destroy()
        w.after(350,smoke)
    elif '--smoke' in sys.argv:w.after(1000,w.destroy)
    w.mainloop()
if __name__=='__main__':main()
