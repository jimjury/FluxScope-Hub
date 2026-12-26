"""First-run setup; only private configuration and verified official installers."""
import json,re,hashlib,subprocess,webbrowser,ctypes,time,os,sys
from pathlib import Path
import common as C
import releases as R
CPU_TORCH='torch==2.15.0'

def install_source(root):
    if C.project_services(root):raise RuntimeError('请先停止服务。')
    # Source and EXEs have independent release identities; never use legacy latest.
    revision=R.source_release()
    backup,count=C.update(root,revision)
    initialize_project(root)
    return backup,count

def initialize_project(root):
    cfg=C.safe_dest(root,'runtime/config/catalog.json')
    cfg.parent.mkdir(parents=True,exist_ok=True)
    try:
        with cfg.open('x',encoding='utf-8') as out:json.dump({'models':[],'weights':[],'datasets':[]},out)
    except FileExistsError:pass


def installer_signature(path,root):
    literal=str(path).replace("'","''")
    script="$ErrorActionPreference='Stop'; Import-Module ($PSHOME+'/Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1'); $s=Get-AuthenticodeSignature -LiteralPath '"+literal+"'; if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Tailscale'){exit 1}"
    powershell=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    code,_=C.command(powershell,['-NoProfile','-NonInteractive','-Command',script],root,30)
    if code:raise RuntimeError('Tailscale 安装包数字签名无效，已阻止安装。')

def download_tailscale(root):
    metadata=R.get_json('https://pkgs.tailscale.com/stable/?mode=json')
    name=next((n for n in metadata.get('Exes',[]) if re.fullmatch(r'tailscale-setup-[0-9.]+\.exe',n)),None)
    if not name:raise RuntimeError('官方安装包索引无效，请使用官网下载页面。')
    dest=root/'private/installers'/name;dest.parent.mkdir(parents=True,exist_ok=True)
    temporary=dest.with_name('.'+dest.stem+'.download.exe');total=0
    try:
        with R.request('https://pkgs.tailscale.com/stable/'+name,timeout=180) as source,temporary.open('wb') as out:
            while True:
                block=source.read(65536)
                if not block:break
                total+=len(block)
                if total>100*1024**2:raise ValueError('安装包过大')
                out.write(block)
        installer_signature(temporary,root)
        temporary.replace(dest)
        C.atom(root/'private/tailscale-installer.json',json.dumps({'name':name,'sha256':R.sha(dest)}).encode())
        return dest
    finally:
        if temporary.exists():temporary.unlink()

def launch_installer(root):
    record=C.read_json(root/'private/tailscale-installer.json',{})
    name=record.get('name','')
    if not re.fullmatch(r'tailscale-setup-[0-9.]+\.exe',name):raise RuntimeError('请先下载安装包。')
    path=root/'private/installers'/name
    if R.sha(path)!=record.get('sha256'):raise RuntimeError('安装包已改变，请重新下载。')
    installer_signature(path,root)
    if ctypes.windll.shell32.ShellExecuteW(None,'runas',str(path),None,str(root),1)<=32:raise RuntimeError('安装未启动或管理员确认被取消。')

def detect(root):
    exe=C.tailscale_executable()
    if not exe:return '未安装 Tailscale：先下载并安装，然后刷新检测。'
    code,out=C.command(exe,['status','--json'],root)
    try:status=json.loads(out)
    except ValueError:raise RuntimeError('无法连接 Tailscale，请打开客户端或检查服务。')
    state=status.get('BackendState','未知')
    return 'Tailscale：'+state+'；IP：'+', '.join(status.get('TailscaleIPs',[]))+'；设备：'+status.get('Self',{}).get('DNSName','未登录')

def connect(root,login=False):
    exe=C.tailscale_executable()
    if not exe:raise RuntimeError('请先安装 Tailscale。')
    code,_=C.command(exe,['login' if login else 'up','--timeout=60s'],root,75)
    if code:raise RuntimeError('请在 Tailscale 客户端完成登录 / 连接及权限确认，再刷新检测；不会重置已有网络设置。')
    return detect(root)

def save_network(root,cfg):
    if C.project_services(root):raise RuntimeError('请先停止全部服务和 Funnel，再修改配置。')
    old=C.read_json(root/'private/network.json',None)
    # Validate using the same loader without modifying the current project first.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        candidate=Path(d);C.atom(candidate/'private/network.json',json.dumps(cfg).encode());C.network(candidate)
    if C.tailscale_executable():
        exe=C.tailscale_executable();code,out=C.command(exe,['funnel','status','--json'],root)
        if code:raise RuntimeError('无法确认 Funnel 已关闭，配置未保存。')
        if any(json.loads(out or '{}').get(k) for k in ('Web','TCP','AllowFunnel')):raise RuntimeError('请先关闭现有 Funnel/Serve 映射，再修改配置。')
    import socket
    for host,port in ((cfg['resource_host'],cfg['resource_port']),('127.0.0.1',cfg['inference_port'])):
        with socket.socket() as probe:
            if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            probe.bind((host,port))
    if old is not None:C.atom(root/'private/network-backups'/('network-'+str(time.time_ns())+'.json'),json.dumps(old).encode())
    C.atom(root/'private/network.json',json.dumps(cfg).encode())

def build(manager,tabs):
    from tkinter import ttk,messagebox
    import tkinter as tk
    import native_layout
    outer,frame,manager.setup_canvas=native_layout.scrollable(tabs,18);tabs.insert(0,outer,text='首次部署 / 网络设置')
    ttk.Label(frame,text='新电脑部署',font=('Microsoft YaHei UI',16,'bold')).pack(anchor='w')
    ttk.Label(frame,text='① 下载项目源码 → ② 安装 Python 并选择解释器 → ③ 创建独立环境 → ④ 导入自己的 ZIP 并准备缓存\n⑤ 下载/安装 Tailscale → 登录并授权 → 保存网络配置 → 启动全部 → 开启 Funnel',wraplength=970).pack(anchor='w',pady=10)
    def action(name,fn):
        if manager.busy:return
        # Bootstrap must work before project sources or Python exist.
        root=Path(manager.path.get()).resolve();root.mkdir(parents=True,exist_ok=True);manager.root=root
        manager.busy=True;manager.status.set(name+'…');[b.configure(state='disabled') for b in manager.buttons]
        def work():
            import diagnostics
            phase='update_source' if name=='下载项目' else 'operation'
            identity=getattr(manager,'identity',{'component':'manager','revision':R.COMMIT,'version':R.VERSION})
            diagnostics.emit(root,identity,phase,'OPERATION_STARTED')
            try:
                fn(root);diagnostics.emit(root,identity,phase,'OPERATION_OK');manager.events.put(('done',name+'完成'))
            except Exception as e:
                diagnostics.emit(root,identity,phase,'OPERATION_FAILED',**diagnostics.exception_fields(e))
                manager.note(str(e));manager.events.put(('done',name+'失败：'+str(e)))
        import threading
        threading.Thread(target=work,daemon=True).start()
    row=ttk.Frame(frame);row.pack(anchor='w')
    def source(root):
        backup,n=install_source(root);manager.note('源码已就绪；程序文件 '+str(n)+'，旧文件已备份。')
    manager.btn(row,'下载 / 更新项目源码',lambda:action('下载项目',source))
    manager.btn(row,'Python 官方下载',lambda:webbrowser.open('https://www.python.org/downloads/windows/'))
    def environment(root,python):
        manager.offline()
        if not Path(python).is_file() or Path(python).name.lower()!='python.exe':raise RuntimeError('请先安装 Python，并在顶部选择 python.exe。')
        helper=root/'private/inference-env/Scripts/python.exe'
        if not helper.exists():manager.run(root,python,['-m','venv',str(helper.parents[1])],120)
        manager.run(root,str(helper),['-m','pip','install',CPU_TORCH,'--index-url','https://download.pytorch.org/whl/cpu'],1800)
        manager.run(root,str(helper),['-m','pip','install','numpy','pandas','pyarrow','psutil'],900)
        C.atom(root/'private/manager-settings.json',json.dumps(dict(C.read_json(root/'private/manager-settings.json',{}),python=str(helper))).encode());manager.events.put(('python',str(helper)))
    def prepare_environment():
        if messagebox.askyesno('独立环境','仅在 private/inference-env 安装官方 CPU 推理依赖，不修改选定的原环境。继续？'):
            python=manager.py.get();action('准备独立 CPU 环境',lambda root:environment(root,python))
    manager.btn(row,'准备独立 CPU 环境',prepare_environment)
    row=ttk.Frame(frame);row.pack(anchor='w',pady=8)
    manager.btn(row,'下载 Tailscale',lambda:action('下载 Tailscale',lambda root:manager.note('官方签名已验证：'+download_tailscale(root).name)))
    manager.btn(row,'安装 Tailscale',lambda:action('启动安装器',launch_installer))
    def login(root):
        manager.note(connect(root,True))
    manager.btn(row,'登录 / 授权 Tailscale',lambda:action('登录 Tailscale',login))
    manager.btn(row,'连接 Tailscale',lambda:action('连接 Tailscale',lambda root:manager.note(connect(root))))
    manager.btn(row,'刷新安装 / 登录状态',lambda:action('检测环境',lambda root:manager.note(detect(root))))
    cfg=C.network(manager.root);fields={}
    for key,label in [('resource_host','资源监听 IPv4'),('resource_port','资源端口'),('inference_port','本地推理端口'),('funnel_port','Funnel HTTPS 端口')]:
        row=ttk.Frame(frame);row.pack(anchor='w',pady=3);ttk.Label(row,text=label,width=23).pack(side='left')
        value=tk.StringVar(value=str(cfg[key]));fields[key]=value
        ttk.Entry(row,textvariable=value,width=24).pack(side='left')
    def save():
        try:cfg={key:(value.get().strip() if key=='resource_host' else int(value.get())) for key,value in fields.items()}
        except ValueError:messagebox.showerror('网络配置','端口必须是整数。');return
        if cfg['resource_host']!='127.0.0.1' and not messagebox.askyesno('局域网监听','资源端口将可从相应网卡访问，仍要求读取令牌。确认该 IP 属于本机？'):return
        action('保存网络配置',lambda root:save_network(root,cfg))
    save_row=ttk.Frame(frame);save_row.pack(anchor='w')
    manager.btn(save_row,'保存网络配置（先停止服务）',save)
    ttk.Label(frame,text='推荐资源 IP 127.0.0.1；0.0.0.0 监听所有 IPv4 网卡。本地推理始终只监听回环。\nTailscale IP 由账号网络分配，不在此修改 Windows 网卡 IP。Funnel 公网端口只允许 443 / 8443 / 10000。\n安装器会请求 Windows 管理员确认；账号登录和首次 Funnel 授权需本人在浏览器完成。检测结果见“诊断日志”。',wraplength=970).pack(anchor='w',pady=12)
    if not (manager.root/'runtime/main.py').is_file() or not C.tailscale_executable():tabs.select(outer)
