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
if not getattr(sys,'frozen',False):sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import ota_mirror
import diagnostics
import service_identity as I
import component_status as D
import system_status as S

class Manager:
    def __init__(self,w):
        self.w=w;self.root=C.ROOT;self.jobs={};self.busy=False;self.events=queue.Queue();self.public='';self.latest_sha='';self.release=None;self.buttons=[]
        self.snapshot={'components':[]};self.snapshot_root=None;self.checking=False;self.next_check=0;self.identity={'component':'manager','version':R.VERSION,'revision':R.COMMIT}
        if D.CURRENT:self.identity=dict(D.CURRENT)
        w.title('FluxScope / 资源服务管理');w.geometry('1080x790');w.minsize(850,680);w.configure(bg='#f3f6f3')
        style=ttk.Style();style.theme_use('clam');style.configure('.',font=('Microsoft YaHei UI',10));style.configure('TFrame',background='#f3f6f3');style.configure('TLabel',background='#f3f6f3',foreground='#1b382a');style.configure('TButton',padding=6);style.configure('Accent.TButton',background='#17694d',foreground='white')
        head=ttk.Frame(w,padding=18);head.pack(fill='x');ttk.Label(head,text='FluxScope / 资源服务管理',font=('Microsoft YaHei UI',19,'bold')).pack(anchor='w')
        self.path=tk.StringVar(value=str(self.root));self.py=tk.StringVar(value=(C.python_candidates(self.root) or [''])[0])
        config=ttk.Frame(w,padding=(18,0));config.pack(fill='x')
        ttk.Label(config,text='项目目录').grid(row=0,column=0,sticky='w');self.path_entry=ttk.Entry(config,textvariable=self.path);self.path_entry.grid(row=0,column=1,sticky='ew',padx=8);ttk.Button(config,text='浏览',command=self.choose_root).grid(row=0,column=2)
        ttk.Label(config,text='Python 环境').grid(row=1,column=0,sticky='w');self.pybox=ttk.Combobox(config,textvariable=self.py,values=C.python_candidates(self.root));self.pybox.grid(row=1,column=1,sticky='ew',padx=8,pady=6);ttk.Button(config,text='选择',command=self.choose_python).grid(row=1,column=2);config.columnconfigure(1,weight=1);ttk.Button(config,text='打开目录',command=lambda:self.open_directory(self.path.get())).grid(row=0,column=3,padx=6);ttk.Button(config,text='打开目录',command=lambda:self.open_directory(Path(self.py.get()).parent)).grid(row=1,column=3,padx=6)
        self.status=tk.StringVar(value='等待启动');ttk.Label(w,textvariable=self.status,font=('Microsoft YaHei UI',11,'bold'),padding=(18,10)).pack(fill='x')
        tabs=ttk.Notebook(w);tabs.pack(fill='both',expand=True,padx=18,pady=(0,18))
        a=ttk.Frame(tabs,padding=14);b_outer,b,self.maintenance_canvas=L.scrollable(tabs);d=ttk.Frame(tabs,padding=14);tabs.add(a,text='服务与连接');tabs.add(b_outer,text='资源与维护');tabs.add(d,text='诊断日志')
        self.metrics=tk.StringVar(value='正在检查系统状态');ttk.Label(a,textvariable=self.metrics,justify='left',wraplength=760).pack(anchor='w',pady=(0,6))
        table_frame=ttk.Frame(a)
        self.system_table=ttk.Treeview(table_frame,columns=('component','installed','running','state'),show='headings',height=9,selectmode='browse')
        style.configure('Treeview',rowheight=max(24,tkfont.Font(family='Microsoft YaHei UI',size=10).metrics('linespace')+6))
        for col,title,width in [('component','组件',110),('installed','已安装',115),('running','实际运行',115),('state','状态',260)]:
            self.system_table.heading(col,text=title);self.system_table.column(col,width=width,minwidth=90,stretch=True)
        scroll=ttk.Scrollbar(table_frame,orient='vertical',command=self.system_table.yview);scroll.pack(side='right',fill='y');self.system_table.configure(yscrollcommand=scroll.set)
        self.system_table.pack(side='left',fill='both',expand=True)
        self.system_table.bind('<Double-1>',self.status_details)
        self.system_table.bind('<Return>',self.status_details)
        row=ttk.Frame(a);service_actions=row
        self.btn(row,'启动全部',self.start_all,True);self.btn(row,'停止服务',self.stop_all);self.btn(row,'检查本地 / 公网',self.check)
        more=ttk.Menubutton(row,text='更多操作',padding=6);menu=tk.Menu(more,tearoff=False);more.configure(menu=menu)
        self.service_menu=menu
        for label,command in [('重启服务',self.restart),('清理旧服务',self.clear_old),('打开推理网页',lambda:webbrowser.open(C.local_url(self.root,True))),('开启 Funnel',self.enable),('关闭 Funnel',self.disable_funnel),('复制公网地址',self.copy_url),('复制令牌',self.copy_token)]:menu.add_command(label=label,command=command)
        more.place(x=0,y=0);row._buttons.append(more);self.buttons.append(more)
        footer=ttk.Label(a,text='关闭窗口后，后台服务与 Funnel 继续运行。',wraplength=740)
        footer.pack(side='bottom',fill='x',pady=6);service_actions.pack(side='bottom',fill='x',pady=3);table_frame.pack(fill='both',expand=True,pady=(0,8))
        self.cache=tk.StringVar(value='缓存统计尚未生成');ttk.Label(b,textvariable=self.cache,justify='left',wraplength=950).pack(anchor='w',pady=10)
        row=ttk.Frame(b);row.pack(fill='x',pady=6)
        self.btn(row,'导入实验资源 ZIP',self.import_zip);self.btn(row,'准备全部数据缓存',self.prepare,True);self.btn(row,'安装 Parquet 依赖',self.deps);self.btn(row,'清理旧版缓存',self.clean)
        row=ttk.Frame(b);row.pack(fill='x',pady=6)
        self.btn(row,'更新访问令牌',self.rotate);self.check_button=self.btn(row,'检测更新',self.check_update);self.check_button.configure(width=10);self.btn(row,'应用源码更新',self.apply_update);self.btn(row,'更新软件',self.update_self)
        row=ttk.Frame(b);row.pack(fill='x',pady=6)
        self.btn(row,'准备浏览器模型',self.prepare_browser);self.btn(row,'启用 / 更新远程推理令牌',self.enable_compute);self.btn(row,'复制推理令牌',self.copy_compute);self.btn(row,'禁用远程推理',self.disable_compute)
        row=ttk.Frame(b);row.pack(fill='x',pady=6);self.btn(row,'同步固件镜像',self.sync_ota_mirror)
        ttk.Label(b,text='更新仅替换程序文件；数据、配置、令牌和实验记录保留。更新前停止服务并备份旧源码。软件与服务源码分别检测更新。',wraplength=850).pack(anchor='w',pady=12)
        self.tabs=tabs;self.maintenance_tab=b_outer;self.diagnostic_tab=d;self.service_tab=a
        W.build(self,tabs)
        self.log=tk.Text(d,bg='#172820',fg='#d9eadf',insertbackground='white',font=('Consolas',10),wrap='word',state='disabled');self.log.pack(fill='both',expand=True)
        row=ttk.Frame(d);row.pack(fill='x');self.btn(row,'导出诊断包',self.export_log);self.btn(row,'最近 HTTP 请求',self.recent);self.btn(row,'清空显示',self.clear_log);self.btn(row,'日志目录',lambda:self.open_directory(C.service_log(self.root,'资源').parent))
        w.protocol('WM_DELETE_WINDOW',self.close);w.after(300,self.tick)
        for label in ('资源','推理'):
            log=C.service_log(self.root,label)
            if log.is_file():
                with log.open('rb') as previous:
                    previous.seek(max(0,log.stat().st_size-8192));tail=previous.read().decode('utf-8',errors='replace')
                self.note(label+' 后台日志（最近片段）\n'+tail)
    def btn(self,parent,label,fn,accent=False):
        b=ttk.Button(parent,text=label,command=fn,style='Accent.TButton' if accent else 'TButton');self.buttons.append(b)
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
    def validate(self,need_python=True,need_project=True):
        root=Path(self.path.get()).resolve()
        if need_project and (not (root/'tools/share_vm.py').is_file() or not (root/'runtime/main.py').is_file()):raise RuntimeError('请选择 FluxScope-Hub 项目根目录。')
        if need_python and not Path(self.py.get()).is_file():raise RuntimeError('请选择已有 Conda 环境中的 python.exe。')
        self.root=root
        if need_python:C.atom(root/'private/manager-settings.json',json.dumps(dict(C.read_json(root/'private/manager-settings.json',{}),python=self.py.get())).encode())
        return root
    def open_directory(self,path):
        try:R.open_folder(path)
        except Exception as e:messagebox.showinfo('目录',str(e))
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
        except Exception as e:messagebox.showerror('配置',str(e));return
        self.busy=True;self.status.set(name+'…');[b.configure(state='disabled') for b in self.buttons]
        py=self.py.get();root=self.root
        def worker():
            phase=diagnostics.ACTION_PHASES.get(name,'operation')
            diagnostics.emit(root,self.identity,phase,'OPERATION_STARTED')
            try:
                fn(root,py);diagnostics.emit(root,self.identity,phase,'OPERATION_OK');self.events.put(('done',name+'完成'))
            except Exception as e:
                fields=diagnostics.exception_fields(e)
                diagnostics.emit(root,self.identity,phase,'OPERATION_FAILED',**fields)
                self.events.put(('done',name+'失败：'+str(e)));self.note('ERROR '+type(e).__name__+': '+str(e)+' ['+fields['error_site']+']')
        threading.Thread(target=worker,daemon=True).start()
    def spawn(self,key,root,py,args,port):
        if key in self.jobs and self.jobs[key].poll() is None:
            self.note(key+' already starting/running');return
        if C.project_service_running(root,args[0]):
            self.note(key+' 已在后台运行，可直接查看状态或停止服务。');return
        if C.port_open(port):
            self.note(f'HUB_PORT_{port}: 已有服务监听；不会关闭未知进程。');return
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
            if not archive.is_file():raise RuntimeError('未登记数据；请先导入 SOC_View.zip')
            self.run(root,py,['tools/import_local_archive.py',str(archive)],1800)
        cfg=C.network(root)
        self.spawn('资源',root,py,['tools/share_vm.py','--host',cfg['resource_host'],'--port',str(cfg['resource_port'])],cfg['resource_port']);self.spawn('推理',root,py,['runtime/main.py','serve','--no-browser','--port',str(cfg['inference_port'])],cfg['inference_port'])
        self.note('服务在后台独立运行，关闭窗口可继续使用。资源索引准备期间可能暂未监听。')
    def start_all(self):self.action('启动服务',self.start_impl)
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
        self.note('停止已确认属于当前项目的后台服务：'+str(C.stop_project_listeners(root)))
        if C.services_open(root):raise RuntimeError('端口仍被其他程序占用；未停止未知进程。请检查配置中的资源 / 推理端口。')
    def stop_all(self):
        if messagebox.askyesno('停止服务','确认已结束推理和下载？将停止本项目全部后台服务并关闭本项目 Funnel 映射。其他程序和 Tailscale 客户端保留。'):self.action('停止服务',self.stop_all_impl,False)
    def stop_all_impl(self,root,py):
        error=None
        try:
            if C.disable_project_funnel(root):self.public='';self.note('本项目 Funnel 已关闭。')
        except Exception as e:error=e
        self.stop_impl(root,py)
        if error:raise RuntimeError('本地服务已停止；Funnel 未确认关闭：'+str(error))
    def clear_old(self):
        if messagebox.askyesno('清理旧服务','确认已结束推理和下载？仅停止入口脚本属于当前项目的后台进程。'):
            def fn(r,p):
                self.stop_impl(r,p);self.note('已停止旧项目进程 '+str(C.stop_project_listeners(r)))
                if C.services_open(r):self.note('端口仍被未知或不可停止的程序占用。')
            self.action('清理旧服务',fn,False)
    def restart(self):
        if messagebox.askyesno('重启','确认已结束推理和下载？'):
            def fn(r,p):self.stop_impl(r,p);self.start_impl(r,p)
            self.action('重启服务',fn)
    def run(self,r,p,args,timeout=600):
        code,out=C.command(p,args,r,timeout);self.note(out)
        if code:raise RuntimeError('进程退出代码 '+str(code))
    def check(self):
        def fn(r,p):
            local=C.probe(C.local_url(r)+'/health',timeout=3)
            if local.get('status')!=200 or local.get('body',{}).get('service')!='FluxScope resource gateway':raise RuntimeError('本地资源服务健康检查失败。')
            snapshot=S.collect(r,public=True);self.events.put(('snapshot',(str(r),snapshot)))
            for row in snapshot['components']:self.note(S.LABELS[row['component']]+'：'+S.STATES.get(row['state'],row['state']))
            _,self.public=C.tailscale(r)
            auth=C.token(r)
            for phase,url in [('local_catalog',C.local_url(r)),('public_catalog',self.public)]:
                result=C.probe(url+'/api/resources?group=summary',auth)
                diagnostics.emit(r,self.identity,phase,'OK' if result.get('status')==200 else 'HTTP_ERROR',status=result.get('status',0))
                if result.get('status')!=200:raise RuntimeError('资源访问检查失败：'+phase)
        self.action('连接诊断',fn,False)
    def enable(self):
        if not messagebox.askyesno('公网共享','只公开配置中的带令牌资源端口；确认启用？'):return
        def fn(r,p):
            self.public=C.set_funnel(r,True);self.note('Funnel 已开启 / 更新。')
        self.action('开启 Funnel',fn,False)
    def disable_funnel(self):
        def fn(r,p):C.set_funnel(r,False);self.public='';self.note('公网已关闭，本地服务保留。')
        self.action('关闭 Funnel',fn,False)
    def copy_url(self):
        try:
            if not self.public:raise RuntimeError('请先点击连接诊断获取地址')
            self.w.clipboard_clear();self.w.clipboard_append(self.public);self.status.set('公网地址已复制')
        except Exception as e:messagebox.showerror('复制',str(e))
    def copy_token(self):
        try:self.validate(False);v=C.token(self.root);self.w.clipboard_clear();self.w.clipboard_append(v);self.status.set('令牌已复制（请勿公开）')
        except Exception as e:messagebox.showerror('复制',str(e))
    def offline(self):
        root=getattr(self,'root',C.ROOT)
        if C.services_open(root) or any(p.poll() is None for p in self.jobs.values()) or C.project_services(root):raise RuntimeError('请先停止服务及数据准备任务。')
    def import_zip(self):
        path=filedialog.askopenfilename(filetypes=[('ZIP','*.zip')])
        if path:
            def fn(r,p):self.offline();self.run(r,p,['tools/import_local_archive.py',path],1800)
            self.action('导入资源',fn)
    def prepare(self):
        if not messagebox.askyesno('准备压缩缓存','在独立缓存环境中校验并转换数据，缺少依赖时只安装到 private/parquet-env。不会改动训练环境。继续？'):return
        def fn(r,p):
            self.offline();helper=self.cache_environment(r,p)
            self.run(r,str(helper),['tools/prepare_cache.py'],1800)
        self.action('准备 Parquet 缓存',fn)
    def prepare_browser(self):
        if not messagebox.askyesno('准备浏览器模型','准备已登记的兼容 GRU / SOHUDA，使用现有推理 Python 环境，不修改原权重。请先停止服务。继续？'):return
        legacy=messagebox.askyesno('旧权重格式','如果安全权重读取失败，是否允许读取你确认可信的旧 PyTorch checkpoint？陌生来源请选择否。')
        def fn(r,p):
            self.offline();self.run(r,p,['tools/browser_assets.py']+(['--trusted-legacy'] if legacy else []),7200)
        self.action('准备浏览器模型',fn)
    def cache_environment(self,r,p):
        helper=r/'private/parquet-env/Scripts/python.exe'
        if not helper.is_file():self.run(r,p,['-m','venv',str(helper.parents[1])],120)
        code,_=C.command(str(helper),['-c','import pandas,pyarrow,psutil'],r,30)
        if code:self.run(r,str(helper),['-m','pip','install','pandas','pyarrow','psutil'],900)
        return helper
    def deps(self):
        if messagebox.askyesno('安装独立缓存依赖','仅在 private/parquet-env 安装缓存依赖，不修改训练环境。继续？'):
            self.action('安装独立缓存依赖',lambda r,p:self.cache_environment(r,p))
    def clean(self):
        if messagebox.askyesno('缓存维护','清理已退役的 v1 Parquet 缓存，不删除原始数据或当前缓存？'):
            self.action('清理旧缓存',lambda r,p:(self.offline(),self.note('释放字节 '+str(C.cleanup_cache(r)[0]))),False)
    def rotate(self):
        if messagebox.askyesno('更新令牌','停止资源服务后生成新令牌；所有旧 ESP32 令牌失效，需要重新保存配置。确认？'):
            def fn(r,p):self.offline();C.rotate(r);self.note('令牌已更新；请复制并重新配置 ESP32。')
            self.action('更新令牌',fn,False)
    def enable_compute(self):
        if messagebox.askyesno('远程推理','只允许远程选择本机已登记的可信模型和权重并运行；Funnel 为公网入口，启用独立推理令牌？请先确认所有登记权重可信。'):
            def fn(r,p):
                C.enable_compute(r);self.note('远程推理已启用；复制独立令牌到云端推理页。')
            self.action('启用远程推理',fn,False)
    def copy_compute(self):
        try:
            self.validate(False);v=(self.root/'private/compute-token.txt').read_text(encoding='ascii').strip();self.w.clipboard_clear();self.w.clipboard_append(v);self.status.set('推理令牌已复制，请勿公开')
        except Exception as e:messagebox.showerror('推理令牌',str(e))
    def disable_compute(self):
        if messagebox.askyesno('禁用远程推理','关闭后不接受远程任务或查询；已开始的任务需在本地观测台停止。确认？'):
            def fn(r,p):
                (r/'private/compute-token.txt').unlink(missing_ok=True);self.note('远程推理已禁用')
            self.action('禁用远程推理',fn,False)
    def sync_ota_mirror(self):
        def fn(r,p):
            if not (r/'tools/ota_mirror.py').is_file():
                raise RuntimeError('请先部署支持固件镜像的服务源码')
            def reader(url,limit):
                with R.request(url,timeout=60) as response:data=response.read(limit+1)
                if not 0<len(data)<=limit:raise ValueError('OTA_MIRROR_SIZE')
                return data
            tag=ota_mirror.sync(r/'private'/'ota-mirror',reader)
            self.note(tag)
            self.note('已同步正式固件镜像；设备更新仍独立验证签名和 SHA256。')
        self.action('同步固件镜像',fn,False)
    def check_update(self):
        def fn(r,p):
            self.release=None;self.latest_sha=''
            errors=[]
            try:
                self.release=R.component_release('manager');self.note('管理器：本机 '+R.version_label()+' / 发布 '+R.version_label(self.release)+(' · 有可用更新' if R.update_available(self.release) else ' · 无需更新'))
            except Exception as e:errors.append('软件：'+str(e))
            try:
                self.latest_sha=R.source_release();self.note('服务源码发布 '+self.latest_sha[:8]+' / 本地源码 '+((r/'private/installed-commit.txt').read_text().strip() if (r/'private/installed-commit.txt').is_file() else '未知'))
            except Exception as e:errors.append('源码：'+str(e))
            if errors:raise RuntimeError('；'.join(errors))
        self.action('检测更新',fn,False)
    def apply_update(self):
        if not self.latest_sha:messagebox.showinfo('更新','请先检测更新');return
        installed=self.root/'private/installed-commit.txt'
        if installed.is_file() and installed.read_text(encoding='ascii').strip()==self.latest_sha and I.source_integrity(self.root)=='VERIFIED':
            self.note('源码已是当前发布版本且文件校验通过。');self.status.set('源码已是当前版本');return
        if messagebox.askyesno('更新','确认停止服务后同步源码？旧文件将备份，保留实验数据、令牌和配置。'):
            def fn(r,p):self.offline();b,n=C.update(r,self.latest_sha);self.note(f'已更新 {n} 个源码文件，备份：{b}')
            self.action('应用更新',fn,False)
    def update_self(self):
        if not self.release:messagebox.showinfo('更新','请先检测更新');return
        if not R.update_available(self.release):messagebox.showinfo('更新','管理器已是该发布版本');return
        if messagebox.askyesno('更新软件','停止服务后更新本 EXE 并重新启动？旧版将保留。'):
            def fn(r,p):self.offline();R.start_update(self.release,'FluxScope-Manager.exe');self.events.put(('exit',''))
            self.action('更新软件',fn,False)
    def recent(self):
        m=C.read_json(self.root/'private/service-metrics.json',{})
        for row in m.get('recent',[]):self.note(time.strftime('%H:%M:%S',time.localtime(row['time']))+' | '+str(row))
    def export_log(self):
        p=filedialog.asksaveasfilename(initialfile='FluxScope-diagnostics.zip',defaultextension='.zip',filetypes=[('ZIP','*.zip')])
        if p:
            self.action('导出诊断包',lambda r,py:S.export(r,p,S.collect(r)),False,False)
    def status_details(self,event=None):
        selected=self.system_table.selection()
        if not selected:return
        index=self.system_table.index(selected[0]);row=self.snapshot['components'][index]
        dialog=tk.Toplevel(self.w);dialog.title(S.LABELS[row['component']]);dialog.geometry('680x270');dialog.transient(self.w)
        text=tk.Text(dialog,wrap='word',height=8,font=('Consolas',10));text.pack(fill='both',expand=True,padx=14,pady=14)
        content=json.dumps(row,ensure_ascii=False,indent=2);text.insert('1.0',content);text.configure(state='disabled')
        ttk.Button(dialog,text='复制详情',command=lambda:(dialog.clipboard_clear(),dialog.clipboard_append(content))).pack(side='left',padx=14,pady=(0,12))
        ttk.Button(dialog,text='关闭',command=dialog.destroy).pack(side='right',padx=14,pady=(0,12))
    def refresh_status(self):
        if self.checking:return
        try:root=Path(self.path.get()).resolve()
        except (OSError,ValueError):self.metrics.set('项目目录无效');return
        self.checking=True
        def work():
            try:self.events.put(('snapshot',(str(root),S.collect(root))))
            except Exception as error:self.events.put(('status_error',type(error).__name__))
            finally:self.events.put(('status_finished',''))
        threading.Thread(target=work,daemon=True).start()
    def clear_log(self):
        self.log.configure(state='normal');self.log.delete('1.0','end');self.log.configure(state='disabled')
    def tick(self):
        while True:
            try:k,v=self.events.get_nowait()
            except queue.Empty:break
            if k=='python':self.py.set(v);continue
            if k=='exit':self.w.destroy();return
            if k=='status_finished':self.checking=False;continue
            if k=='status_error':self.metrics.set('状态检查失败：'+v);continue
            if k=='snapshot':
                root,snapshot=v
                if Path(root)!=Path(self.path.get()).resolve():continue
                previous=next((x for x in self.snapshot.get('components',[]) if x['component']=='funnel'),None) if self.snapshot_root==root else None
                if previous:
                    for row in snapshot['components']:
                        if row['component']=='funnel' and row['state']=='NOT_CHECKED':row.update(previous)
                self.snapshot=snapshot;self.snapshot_root=root
                for child in self.system_table.get_children():self.system_table.delete(child)
                for row in snapshot['components']:
                    installed=S.STATES.get(row['installed'],row['installed']) if row['installed']!='unknown' else '未核验'
                    running=row['running'] if row['running']!='unknown' else '—'
                    state=S.STATES.get(row['state'],row['state'])
                    if row['component']=='funnel' and row['state']!='NOT_CHECKED':state+=' · '+time.strftime('%H:%M:%S',time.localtime(row['checked']))
                    self.system_table.insert('','end',values=(S.LABELS[row['component']],installed,running,state))
                self.metrics.set('本机组件 · 最近检查 '+time.strftime('%H:%M:%S',time.localtime(snapshot['checked'])))
                continue
            v=R.display_message(v)
            if k=='done':
                self.busy=False;self.status.set(v);[b.configure(state='normal') for b in self.buttons]
            else:
                self.log.configure(state='normal');self.log.insert('end',R.dated(v)+'\n')
                if int(self.log.index('end-1c').split('.')[0])>2000:self.log.delete('1.0','201.0')
                self.log.see('end');self.log.configure(state='disabled')
        for k,p in list(self.jobs.items()):
            if p.poll() is not None:self.jobs.pop(k,None)
        self.path_entry.configure(state='disabled' if self.busy or self.jobs else 'normal');self.pybox.configure(state='disabled' if self.busy or self.jobs else 'normal')
        if time.monotonic()>=self.next_check:
            self.next_check=time.monotonic()+15;self.refresh_status()
        r=C.read_json(self.root/'runtime/library/hub_parquet/report.json',{})
        self.cache.set(f"已检查数据 {r.get('total','—')} 项；优先 Parquet {r.get('preferred_parquet','—')} 项\n原始大小 {r.get('original_bytes',0)/1024**2:.2f} MiB；优先格式 {r.get('preferred_bytes',0)/1024**2:.2f} MiB\n转换状态：{dict(__import__('collections').Counter(x.get('reason','unknown') for x in r.get('datasets',[])))}\n磁盘剩余：{C.shutil.disk_usage(self.root if self.root.exists() else Path.home()).free/1024**3:.1f} GiB")
        self.w.after(1500,self.tick)
    def close(self):
        if self.busy:messagebox.showinfo('处理中','请先等待当前操作结束。');return
        self.w.destroy()

def main():
    if R.special_mode():return
    if sys.argv[1:]==['--enable-compute']:
        C.enable_compute(C.ROOT);return
    D.start('manager')
    if os.name=='nt':
        dll=ctypes.WinDLL('kernel32',use_last_error=True);dll.CreateMutexW.restype=ctypes.c_void_p
        name='Local\\FluxScopeManagerHub4'+(str(os.getpid()) if any(x in sys.argv for x in ('--smoke','--smoke-online')) else '')
        mutex=dll.CreateMutexW(None,False,name)
        if ctypes.get_last_error()==183:
            ctypes.windll.user32.MessageBoxW(None,'管理器已经运行。','FluxScope',0x40);return
    w=tk.Tk();manager=Manager(w)
    if '--maintenance-smoke' in sys.argv:
        import maintenance_smoke
        manager.path.set(str(Path.cwd()));manager.tabs.select(manager.diagnostic_tab);w.geometry('850x680')
        maintenance_smoke.schedule(w,next(b for b in manager.buttons if b.cget('text')=='导出诊断包'),'manager',lambda:manager.status.get()+' '+manager.log.get('1.0','end'),lambda:not manager.busy)
    elif '--smoke-online' in sys.argv:
        manager.path.set(str(Path.cwd()))
        deadline=time.monotonic()+120;started=False
        def smoke():
            nonlocal started
            if not started:
                try:
                    w.geometry('850x680');manager.tabs.select(manager.maintenance_tab);w.update_idletasks()
                    assert manager.check_button.cget('text')=='检测更新'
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
