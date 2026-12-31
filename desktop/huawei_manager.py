"""Huawei-specific two-EXE workflow. The controller lives on Windows, the service on Ubuntu."""
import json,os,sys,threading,queue,subprocess,time,webbrowser,tempfile,zipfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
import common as C
import native_controls as N
import native_design as D
import native_layout as L
from access_view import Panel
from huawei_access import RemoteRegistry
import hashlib
import releases as R
import huawei_client as H

NAME='FluxScope-Huawei-Manager.exe'
class Manager:
    def __init__(self,w):
        self.w=w;self.q=queue.Queue();self.busy=False;self.manifest=None;self.buttons=[];self.callback_buttons={};self.profile=None;self.after_ids=set()
        w.bind('<Destroy>',self.destroyed,add='+')
        self.settings=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope-Huawei'
        cfg=C.read_json(self.settings/'manager.json',{})
        self.host=tk.StringVar(value=cfg.get('host',''));self.port=tk.StringVar(value=str(cfg.get('port',22)));self.fp=tk.StringVar(value=cfg.get('fingerprints',''));self.password=tk.StringVar();self.key=tk.StringVar(value=cfg.get('key',''))
        self.root=tk.StringVar(value=cfg.get('pc_root',str(Path.home()/'FluxScope-Huawei-PC')));self.py=tk.StringVar(value=cfg.get('python',''));self.route=tk.StringVar(value=cfg.get('route','usb'))
        self.status=tk.StringVar(value='尚未连接 · '+R.version_label());self.local_status=tk.StringVar(value='本地服务未检查');self.summary=tk.StringVar(value='首次部署：验证 SSH → 部署程序 → 导入资源 → 授权公网 → 配置设备')
        w.title('FluxScope 华为云管理器 '+R.version_label());w.geometry('1180x820');w.minsize(1000,650)
        N.theme(w,modern=True)
        h=ttk.Frame(w,padding=16);h.pack(fill='x');ttk.Label(h,text='华为云资源管理',font=('Microsoft YaHei UI',19,'bold')).pack(anchor='w');ttk.Label(h,textvariable=self.status,wraplength=930).pack(anchor='w',pady=5)
        tabs=ttk.Notebook(w);self.tabs=tabs;tabs.pack(fill='both',expand=True,padx=16,pady=(0,12))
        remote_tab,remote,self.remote_canvas=L.scrollable(tabs,16)
        local_tab,local,self.local_canvas=L.scrollable(tabs,16)
        release_tab,release,self.release_canvas=L.scrollable(tabs,16)
        logs=ttk.Frame(tabs,padding=12)
        for f,t in [(remote_tab,'云端部署 / 资源'),(local_tab,'本地推理 / 设备'),(release_tab,'更新中心'),(logs,'诊断日志')]:tabs.add(f,text=t)
        self.service_tab=remote_tab;self.path=tk.StringVar();self.public=''
        def identity(*args):
            key='|'.join(v.get() for v in (self.host,self.port,self.fp))
            self.path.set(str(self.settings/'connections'/hashlib.sha256(key.encode()).hexdigest()))
            self.public='https://'+self.host.get()+':8766' if self.host.get() else ''
        for variable in (self.host,self.port,self.fp):variable.trace_add('write',identity)
        identity();self.access_panel=Panel(self,tabs,C,backend=lambda:RemoteRegistry(self.snap()))
        grid=ttk.Frame(remote);grid.pack(fill='x');grid.columnconfigure(1,weight=1)
        for i,(label,var) in enumerate([('服务器公网 IPv4',self.host),('SSH 端口',self.port),('SSH SHA256 指纹（空格分隔）',self.fp),('root 密码（仅内存）',self.password),('私钥路径（可选）',self.key)]):
            ttk.Label(grid,text=label).grid(row=i,column=0,sticky='w',pady=4);ttk.Entry(grid,textvariable=var,show='*' if var is self.password else '',width=8 if var is self.port else 30).grid(row=i,column=1,sticky='w' if var is self.port else 'ew',padx=8)
        ttk.Button(grid,text='选择私钥',command=lambda:self.select(self.key)).grid(row=4,column=2)
        ttk.Button(grid,text='所在目录',command=lambda:self.open_directory(Path(self.key.get()).expanduser().resolve().parent)).grid(row=4,column=3,padx=6)
        ttk.Label(remote,text='通过已登录的华为云 CloudShell 获取 SSH 指纹，不自动信任陌生主机。不会保存密码。',wraplength=850).pack(anchor='w',pady=8)
        self.row(remote,[('测试 SSH / 保存配置',lambda:self.task('SSH 验证',self.ssh_test)),('查看状态',lambda:self.task('状态',lambda s:self.remote_status(s))),('部署 / 更新服务器',self.deploy)],True)
        self.row(remote,[('导入实验 ZIP',self.import_zip),('启动',lambda:self.remote('start')),('停止',lambda:self.remote('stop')),('重启',lambda:self.remote('restart')),('回退上一版',lambda:self.remote('rollback',True))])
        self.row(remote,[('开启公网 8766',lambda:self.remote('publish',True)),('关闭公网',lambda:self.remote('private',True)),('更新令牌',lambda:self.remote('rotate',True)),('刷新证书',lambda:self.remote('renew')),('远程日志',lambda:self.remote('logs'))])
        self.row(remote,[('准备无损 Parquet 缓存',lambda:self.remote('cache',True)),('同步服务器与本地源码',self.sync_all),('同步固件镜像',self.sync_ota_mirror)])
        self.row(remote,[('启用云端 CPU 推理',lambda:self.remote('compute-enable',True)),('禁用云端推理',lambda:self.remote('compute-disable',True)),('复制推理令牌',self.copy_compute)])
        ttk.Label(remote,textvariable=self.summary,wraplength=850,justify='left').pack(anchor='w',pady=12)
        ttk.Label(remote,text='公网默认为关闭。需先确认备案/接入规则，并由你在华为云控制台允许 TCP 8766；不自动改防火墙、22/443/5678。默认只读；远程 CPU 推理需单独启用，内存受限。',wraplength=850).pack(anchor='w')
        loc=ttk.Frame(local);loc.pack(fill='x');loc.columnconfigure(1,weight=1)
        for i,(label,var,fn) in enumerate([('独立电脑端目录',self.root,lambda:self.select(self.root,True)),('已有 Python / Conda',self.py,lambda:self.select(self.py))]):
            ttk.Label(loc,text=label).grid(row=i,column=0,sticky='w',pady=6);ttk.Entry(loc,textvariable=var).grid(row=i,column=1,sticky='ew',padx=8);ttk.Button(loc,text='选择',command=fn).grid(row=i,column=2)
            ttk.Button(loc,text='打开目录',command=lambda v=var:self.open_directory(Path(v.get()).expanduser().resolve() if v is self.root else Path(v.get()).expanduser().resolve().parent)).grid(row=i,column=3,padx=6)
        self.row(local,[('下载 / 更新本地源码',self.update_pc),('导入本地 ZIP',self.local_import),('获取连接配置',lambda:self.task('连接配置',self.get_profile)),('配置 USB 设备',self.device)])
        self.row(local,[('导出连接 JSON',self.export),('导出 CA 证书',self.export_ca),('测试公网 TLS',self.test_public),('打开 ESP32 网页',self.open_device)])
        ttk.Radiobutton(local,text='USB 转发：电脑可离线，ESP32 必须联网',variable=self.route,value='usb').pack(anchor='w',pady=5)
        ttk.Radiobutton(local,text='电脑 HTTPS 直连：使用专属 CA，不经过 USB',variable=self.route,value='direct').pack(anchor='w',pady=5)
        self.row(local,[('启动本地推理',self.start_local),('打开观测台',lambda:webbrowser.open('http://127.0.0.1:8879/')),('停止本地服务',self.stop_local)],True)
        ttk.Label(local,textvariable=self.local_status,wraplength=800).pack(anchor='w',pady=6)
        ttk.Label(local,text='本地资源、缓存、记录均存放在独立目录。沿用现有可信 Python 环境；不修改训练环境。浏览器直连需要可信证书，因此私有 CA 模式使用本地专业版直连，不要求导入全局根证书。',wraplength=850).pack(anchor='w',pady=8)
        ttk.Label(release,text='更新状态',font=('Microsoft YaHei UI',16,'bold')).pack(anchor='w')
        self.release_text=tk.StringVar(value='尚未检查华为云正式版')
        ttk.Label(release,textvariable=self.release_text,wraplength=850).pack(anchor='w',pady=12)
        self.row(release,[('检测更新',self.check_release),('更新软件',self.self_update),('获取对应烧录器 EXE',self.get_flasher),('获取电脑工作台 EXE',self.get_pc)],True)
        ttk.Label(release,text='独立更新通道：软件、源码与固件分别检测更新，下载长度和 SHA256 校验。更新前本人确认；旧 EXE 与服务器版本保留。',wraplength=850).pack(anchor='w',pady=8)
        self.software_backup=tk.BooleanVar(value=True)
        ttk.Checkbutton(release,text='更新软件后保留旧版 EXE 备份',variable=self.software_backup).pack(anchor='w',pady=6)
        self.row(release,[('下载连接设置',self.network_settings)])
        self.log=tk.Text(logs,bg='#172820',fg='#d9eadf',wrap='word',state='disabled');self.log.pack(fill='both',expand=True)
        self.row(logs,[('清空显示',self.clear_log),('打开日志目录',lambda:R.open_folder(self.settings))])
        L.fit_window(w,1180,820,min_width=900,min_height=650)
        D.finish(w,repaint=True)
        w.protocol('WM_DELETE_WINDOW',self.close);self.after(150,self.tick)
        if '--smoke' in sys.argv:self.after(800,w.destroy)
        elif '--smoke-huawei' in sys.argv:self.after(100,lambda:self.smoke_callbacks(Path(sys.argv[sys.argv.index('--smoke-huawei')+1])))
        else:self.after(1800,lambda:self.check_release() if not self.busy else None)
    def after(self,delay,fn):
        ident=None
        def call():
            self.after_ids.discard(ident);fn()
        ident=self.w.after(delay,call);self.after_ids.add(ident);return ident
    def destroyed(self,event):
        if event.widget is not self.w:return
        for ident in self.after_ids:
            try:self.w.after_cancel(ident)
            except tk.TclError:pass
        self.after_ids.clear()
    def row(self,parent,items,accent=False):
        row=ttk.Frame(parent);row.pack(fill='x',pady=5)
        for i,(label,fn) in enumerate(items):
            b=ttk.Button(row,text=label,command=fn,style='Accent.TButton' if accent and i==0 else 'TButton');b.pack(side='left',padx=(0,6));self.buttons.append(b);self.callback_buttons[label]=b
    def select(self,var,directory=False):
        value=filedialog.askdirectory() if directory else filedialog.askopenfilename()
        if value:var.set(value)
    def close(self):
        if self.busy:messagebox.showinfo('维护中','请等待本次操作结束后关闭窗口。');return
        self.w.destroy()
    def snap(self):
        return {'host':self.host.get(),'port':self.port.get(),'fingerprints':self.fp.get(),'password':self.password.get(),'key':self.key.get(),'pc_root':self.root.get(),'python':self.py.get(),'route':self.route.get()}
    def access_preflight(self):
        if not self.host.get().strip():return '请先在“云端部署 / 资源”填写服务器 IPv4、SSH 端口和主机指纹。'
        try:H.validate_host(self.host.get(),self.port.get(),self.fp.get())
        except (ValueError,TypeError):return '请检查服务器 IPv4、SSH 端口和 SHA256 主机指纹，再读取访问状态。'
        return ''
    def open_pairing(self):
        try:host,_,_=H.validate_host(self.host.get(),self.port.get(),self.fp.get())
        except ValueError as error:messagebox.showerror('连接配置',str(error),parent=self.w);return
        if messagebox.askyesno('浏览器证书信任','配对页面使用此节点的私有 CA。请先在“本地推理 / 设备”导出 CA，并由浏览器使用者核对、信任该证书；未信任时浏览器会阻止访问。\n\n管理器不会安装系统根证书。证书已就绪，继续打开？',parent=self.w):
            webbrowser.open('https://'+host+':8766/access.html')
    def save(self,s):
        C.atom(self.settings/'manager.json',json.dumps({k:v for k,v in s.items() if k!='password'},ensure_ascii=False).encode())
    def task(self,name,fn):
        if self.busy:return
        s=self.snap();self.busy=True;self.status.set(name+'…')
        for b in self.buttons:b.configure(state='disabled')
        def work():
            try:fn(s);self.q.put(('done',name+'完成'))
            except Exception as e:self.q.put(('log',type(e).__name__+': '+R.display_message(e)[:2000]));self.q.put(('done',name+'失败，请查看诊断'))
        threading.Thread(target=work,daemon=True).start()
    def logline(self,value):self.q.put(('log',str(value)))
    def ssh(self,s):
        return H.SSH(s['host'],s['port'],s['fingerprints'],s['password'],s['key'])
    def ssh_test(self,s):
        with self.ssh(s) as ssh:
            out=ssh.run(['uname','-sm'])
            if 'Linux' not in out:raise RuntimeError('Expected Linux server')
            self.logline('SSH host key verified · '+out.strip());self.save(s)
    def remote_status(self,s):
        with self.ssh(s) as ssh:r=json.loads(ssh.controller('status'))
        m=r.get('metrics',{});self.q.put(('summary',f"版本 V{r.get('version','legacy')} · {r['commit'][:12]} · 服务 {'运行' if r['active'] else '停止'} · 公网 {'开启' if r['public'] else '关闭'} · 云端推理 {'启用' if r.get('compute') else '关闭'}\n{r['url']}\n资源 {m.get('counts',{})} · 请求 {m.get('requests',0)} · 已传输 {m.get('bytes_sent',0)} bytes"))
    def release(self):
        if R.CHANNEL!='huawei':raise RuntimeError('Use the Huawei-channel built EXE')
        self.manifest=R.component_release('manager');self.q.put(('release','正式版 '+R.version_label(self.manifest)+' · '+self.manifest['commit'][:12]));return self.manifest
    def source(self):
        m=R.component_release('source');return m,R.download(m,'FluxScope-Huawei-Source.zip',R.cache(m))
    def deploy(self):
        if not messagebox.askyesno('部署','通过已验证 SSH 安装/更新独立 FluxScope 服务（8766），保留实验资源及其他服务？'):return
        def op(s):
            m,p=self.source()
            with self.ssh(s) as ssh:self.logline(ssh.deploy(p,m,self.progress))
            self.save(s);self.remote_status(s)
        self.task('云端部署 / 更新',op)
    def progress(self,done,total):
        if done==total or done% (4*1024**2)<32768:self.q.put(('status',f'上传 {done/1048576:.1f} / {total/1048576:.1f} MiB'))
    def remote(self,action,confirm=False):
        labels={'publish':'已确认华为云备案和接入要求，允许公开只读 HTTPS 资源服务？还需手动配置 8766 安全组。','rotate':'更换读取令牌后，旧连接文件和设备需要重新配置。继续？','private':'切换为仅本机访问？','rollback':'回退服务器程序到上一版，保留数据？','compute-enable':'安装独立 CPU 推理环境，使用受限内存与 CPU。仅可信模型；可能因服务器配置不足失败。继续？','compute-disable':'停止云端推理，保留历史记录？','cache':'在服务器独立 venv 安装缓存依赖并生成无损 Parquet？会短暂停止 FluxScope；不影响其他服务。'}
        if confirm and not messagebox.askyesno('确认',labels.get(action,action)):return
        def op(s):
            with self.ssh(s) as ssh:self.logline(ssh.controller(action,timeout=2850 if action in ('cache','compute-enable') else 180))
            self.remote_status(s)
        self.task(action,op)
    def copy_compute(self):
        def op(s):
            with self.ssh(s) as ssh:t=ssh.controller('compute-token').strip()
            self.q.put(('clipboard',t))
        self.task('复制推理令牌',op)
    def import_zip(self):
        p=filedialog.askopenfilename(filetypes=[('SOC_View ZIP','*.zip')])
        if not p:return
        def op(s):
            with self.ssh(s) as ssh:self.logline(ssh.import_zip(p,self.progress))
            self.remote_status(s)
        self.task('导入云端资源',op)
    def profile_path(self,s):return Path(s['pc_root']).resolve()/'private/huawei-connection.json'
    def get_profile(self,s):
        with self.ssh(s) as ssh:p=json.loads(ssh.controller('profile'))
        H.profile_check(p,s['host']);C.atom(self.profile_path(s),json.dumps(p).encode());self.profile=p;self.save(s);self.logline('私有连接配置已保存；未在日志显示令牌。')
    def read_profile(self,s):
        p=json.loads(self.profile_path(s).read_text());H.profile_check(p);return p
    def export(self):
        dest=filedialog.asksaveasfilename(defaultextension='.json',initialfile='fluxscope-connection.json')
        if dest:
            self.task('导出私有配置',lambda s:C.atom(Path(dest),json.dumps(self.read_profile(s)).encode()))
    def export_ca(self):
        dest=filedialog.asksaveasfilename(defaultextension='.cer',initialfile='fluxscope-huawei-ca.cer')
        if dest:
            import ssl
            self.task('导出 CA',lambda s:C.atom(Path(dest),ssl.PEM_cert_to_DER_cert(self.read_profile(s)['ca_pem'])))
    def device(self):
        if not messagebox.askyesno('设备配置','将当前私有 CA、服务器地址和读取令牌写入通过 USB 连接的 Huawei 固件？'):return
        self.task('写入 ESP32',lambda s:self.logline('设备连接配置已确认：'+H.provision(self.read_profile(s))['cloud_url']))
    def open_device(self):
        self.task('设备入口',lambda s:self.q.put(('open-url',H.device_base()+'/')))
    def open_directory(self,path):
        try:R.open_folder(path)
        except Exception as exc:messagebox.showerror('打开目录',str(exc),parent=self.w)
    def test_public(self):
        self.task('公网 HTTPS 测试',lambda s:self.logline(H.probe(self.read_profile(s))))
    def network_settings(self):
        import download_network as NET
        cfg=NET.load()
        dlg=tk.Toplevel(self.w);dlg.title('下载连接设置');dlg.geometry('520x270')
        mode=tk.StringVar(value=NET.LABELS[cfg['mode']]);proxy=tk.StringVar(value=cfg['proxy']);seconds=tk.StringVar(value=str(cfg['transfer_timeout']))
        for label,var in [('连接方式',mode),('代理地址',proxy),('传输超时（秒）',seconds)]:
            ttk.Label(dlg,text=label).pack(anchor='w',padx=16,pady=(8,0))
            if var is mode:ttk.Combobox(dlg,textvariable=var,values=list(NET.LABELS.values()),state='readonly').pack(fill='x',padx=16)
            else:ttk.Entry(dlg,textvariable=var).pack(fill='x',padx=16)
        def save():
            try:NET.save({'mode':next(k for k,v in NET.LABELS.items() if v==mode.get()),'proxy':proxy.get(),'transfer_timeout':int(seconds.get())});dlg.destroy()
            except Exception as e:messagebox.showerror('配置',str(e),parent=dlg)
        ttk.Button(dlg,text='保存',command=save).pack(pady=12)
    def check_release(self):
        def op(s):
            rows=[]
            for component,label in [('manager','管理器'),('flasher','烧录器'),('pc','电脑工作台'),('esp32','设备固件'),('source','服务器源码')]:
                try:
                    manifest=R.component_release(component)
                    if component=='manager':self.manifest=manifest
                    rows.append(label+'：'+R.version_label(manifest))
                except Exception as exc:rows.append(label+'：检测失败 '+R.display_message(exc))
            self.q.put(('release','\n'.join(rows)))
        self.task('版本检查',op)
    def self_update(self):
        if not messagebox.askyesno('更新软件','下载并校验最新完整版本后更新软件？'):return
        keep=self.software_backup.get()
        def op(s):
            m=self.release()
            if not R.update_available(m):self.logline('已经是最新版本');return
            R.start_update(m,NAME,keep_backup=keep);self.q.put(('exit',''))
        self.task('自更新',op)
    def get_flasher(self):
        folder=filedialog.askdirectory()
        if folder:
            def op(s):
                m=R.component_release('flasher');self.logline(R.download(m,'FluxScope-ESP32-Flasher.exe',Path(folder)/m['tag']))
            self.task('获取烧录器',op)
    def get_pc(self):
        folder=filedialog.askdirectory()
        if folder:
            def op(s):
                m=R.component_release('pc');self.logline(R.download(m,R.PC_NAME,Path(folder)/m['tag']))
            self.task('获取电脑工作台',op)
    def pc(self,s):
        root=Path(s['pc_root']).resolve()
        if not (root/'huawei/deploy.py').is_file():raise ValueError('请先下载 Huawei 本地源码到独立目录')
        py=Path(s['python'])
        if not py.is_file():raise ValueError('请选择兼容的 Python.exe')
        return root,py
    def apply_pc(self,s,m,z):
            root=Path(s['pc_root']).resolve()
            if (root/'tools/share_vm.py').exists() and not (root/'huawei/deploy.py').exists():raise RuntimeError('请选择独立目录，不覆盖既有 VM 版')
            root.mkdir(parents=True,exist_ok=True)
            backup,count=C.apply_zip(root,z,m['commit'])
            cat=root/'runtime/config/catalog.json'
            if not cat.exists():C.atom(cat,b'{"models":[],"weights":[],"datasets":[]}')
            self.save(s);self.logline(f'更新 {count} 个源码文件；备份 {backup}')
        
    def update_pc(self):
        def op(s):
            m,z=self.source();self.apply_pc(s,m,z)
        self.task('本地源码同步',op)
    def sync_all(self):
        if not messagebox.askyesno('同步','将服务器及独立本地目录同步到同一个正式发布版本？请先停止本地推理。'):return
        def op(s):
            m,z=self.source();self.apply_pc(s,m,z)
            with self.ssh(s) as ssh:self.logline(ssh.deploy(z,m,self.progress))
            self.remote_status(s)
        self.task('同版本同步',op)
    def local_import(self):
        p=filedialog.askopenfilename(filetypes=[('SOC_View ZIP','*.zip')])
        if not p:return
        def op(s):
            root,py=self.pc(s)
            if C.services_open(root):raise RuntimeError('先停止本地推理服务')
            rc,out=C.command(py,['-B','tools/import_local_archive.py',p],root,timeout=1800)
            if rc:raise RuntimeError(out[-1800:])
            self.logline(out)
        self.task('导入本地资源',op)
    def start_local(self):
        def op(s):
            root,py=self.pc(s)
            if C.port_open(8879):
                if C.project_service_running(root,'runtime/main.py'):self.logline('本地服务已运行；切换传输方式前先停止。');return
                raise RuntimeError('8879 occupied by another project')
            env=dict(os.environ)
            env.pop('FLUXSCOPE_HUAWEI_PROFILE',None)
            env.pop('FLUXSCOPE_HUB_URL',None)
            if s['route']=='usb':
                try:env['FLUXSCOPE_HUB_URL']=H.device_base()
                except (OSError,ValueError):self.logline('未发现 USB 设备；本地资源推理仍可使用。')
            if s['route']=='direct':
                self.read_profile(s);env['FLUXSCOPE_HUAWEI_PROFILE']=str(self.profile_path(s))
            log=C.service_log(root,'推理');log.parent.mkdir(parents=True,exist_ok=True)
            with log.open('ab',buffering=0) as f:
                C.external_call(subprocess.Popen,[str(py),'-u','-B','runtime/main.py','serve','--no-browser','--port','8879'],cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,creationflags=C.hidden()|getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0),close_fds=True)
            self.save(s);self.q.put(('local','已请求启动；后台日志 '+str(log)))
        self.task('启动本地服务',op)
    def stop_local(self):
        def op(s):
            root,_=self.pc(s)
            if C.project_service_running(root,'runtime/main.py'):C.stop_project_listeners(root)
            self.q.put(('local','已停止本项目本地服务'))
        self.task('停止本地服务',op)
    def sync_ota_mirror(self):
        def op(s):
            from pathlib import Path
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
            import ota_mirror as mirror
            def reader(url,limit):
                with R.request(url,timeout=60) as response:data=response.read(limit+1)
                if not 0<len(data)<=limit:raise ValueError('OTA_MIRROR_SIZE')
                return data
            with tempfile.TemporaryDirectory() as work:
                root=Path(work)/'mirror'
                tag=mirror.sync(root,reader=reader,channel='huawei')
                package=Path(work)/'ota.zip'
                with zipfile.ZipFile(package,'w',compression=zipfile.ZIP_STORED) as archive:
                    archive.writestr('firmware-release.txt',tag)
                    for name in mirror.FILES:archive.write(root/tag/name,name)
                with self.ssh(s) as ssh:
                    remote,digest=ssh.upload(package,self.progress)
                    try:self.logline(ssh.controller('ota-import',remote,digest))
                    finally:ssh.run(['rm','-f','--',remote])
        self.task('同步固件镜像',op)
    def smoke_callbacks(self,marker):
        """CI-only synthetic transports exercise actual packaged Tk callbacks."""
        from unittest.mock import patch
        import ota_mirror as mirror
        work=tempfile.TemporaryDirectory();self.settings=Path(work.name)/'settings'
        calls=[];uploads=[];commands=[];folders=[];spawned=[];stage=0
        pc_root=Path(work.name)/'pc';pc_root.mkdir();self.route.set('usb')
        def component(name):
            calls.append(name)
            if name=='pc':raise RuntimeError('synthetic PC channel unavailable')
            return {'version':R.VERSION,'commit':R.COMMIT,'tag':'huawei-'+name+'-'+R.VERSION,'files':{}}
        def sync(root,reader=None,channel=None):
            assert channel=='huawei'
            root=Path(root);tag='huawei-fw-1.2.2';(root/tag).mkdir(parents=True)
            for name in mirror.FILES:(root/tag/name).write_bytes(b'fixture')
            return tag
        class SSH:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def upload(self,path,progress=None):
                with zipfile.ZipFile(path) as archive:uploads.append(set(archive.namelist()))
                return '/root/.fluxscope-huawei-staging/'+'a'*32+'.zip','b'*64
            def controller(self,*args):
                commands.append(args);return '固件镜像已同步'
            def run(self,*args):return ''
        mocks=[patch.object(R,'component_release',side_effect=component),patch.object(mirror,'sync',side_effect=sync),patch.object(self,'ssh',return_value=SSH()),patch.object(messagebox,'askyesno',return_value=True),patch.object(R,'start_update'),patch.object(R,'open_folder',side_effect=folders.append),patch.object(H,'device_base',return_value='http://192.168.11.1'),patch.object(self,'pc',return_value=(pc_root,Path(sys.executable))),patch.object(C,'port_open',return_value=False),patch.object(C,'external_call',side_effect=lambda *args,**kwargs:spawned.append(kwargs))]
        for item in mocks:item.start()
        update_mock=mocks[4]
        def finish(error=None):
            for item in reversed(mocks):item.stop()
            marker.write_text('PASS' if error is None else 'FAIL: '+str(error),encoding='utf-8')
            work.cleanup();self.w.destroy()
        def tick():
            nonlocal stage
            if self.busy:self.after(100,tick);return
            try:
                if stage==0:
                    assert calls==['manager','flasher','pc','esp32','source'],calls
                    assert '检测失败' in self.release_text.get() and '服务器源码' in self.release_text.get()
                    stage=1;self.callback_buttons['同步固件镜像'].invoke()
                elif stage==1:
                    assert uploads==[set(mirror.FILES)|{'firmware-release.txt'}],uploads
                    assert commands and commands[0][0]=='ota-import',commands
                    log=self.settings/'manager.log';saved=log.read_bytes()
                    assert '固件镜像已同步' in saved.decode()
                    self.callback_buttons['清空显示'].invoke()
                    assert not self.log.get('1.0','end').strip() and log.read_bytes()==saved
                    self.callback_buttons['打开日志目录'].invoke();assert folders==[self.settings]
                    stage=2;self.callback_buttons['更新软件'].invoke()
                elif stage==2:
                    assert '已经是最新版本' in self.log.get('1.0','end')
                    stage=3;self.callback_buttons['启动本地推理'].invoke()
                else:
                    assert len(spawned)==1 and spawned[0]['env']['FLUXSCOPE_HUB_URL']=='http://192.168.11.1',spawned
                    finish();return
            except Exception as exc:finish(exc);return
            self.after(100,tick)
        self.callback_buttons['检测更新'].invoke();self.after(100,tick)
    def clear_log(self):
        self.log.configure(state='normal');self.log.delete('1.0','end');self.log.configure(state='disabled')
    def tick(self):
        try:
            while True:
                kind,v=self.q.get_nowait()
                if kind=='exit':self.w.destroy();return
                if kind=='done':
                    self.busy=False;self.status.set(v)
                    for b in self.buttons:b.configure(state='normal')
                elif kind=='summary':self.summary.set(v)
                elif kind=='clipboard':self.w.clipboard_clear();self.w.clipboard_append(v)
                elif kind=='status':self.status.set(v)
                elif kind=='open-url':
                    if not webbrowser.open(v):self.logline('请手动打开设备地址：'+v)
                elif kind=='release':self.release_text.set(v)
                elif kind=='local':self.local_status.set(v)
                else:
                    self.settings.mkdir(parents=True,exist_ok=True)
                    line=R.dated(v)
                    with (self.settings/'manager.log').open('a',encoding='utf-8') as stream:stream.write(line+'\n')
                    self.log.configure(state='normal');self.log.insert('end',line+'\n');self.log.see('end')
                    if int(self.log.index('end-1c').split('.')[0])>2000:self.log.delete('1.0','500.0')
                    self.log.configure(state='disabled')
        except queue.Empty:pass
        self.after(150,self.tick)
def main():
    if R.special_mode():return
    import native_paint
    w=tk.Tk();w.withdraw();Manager(w)
    native_paint.reveal(w,lambda:R.confirm_update(w));w.mainloop()
if __name__=='__main__':main()
