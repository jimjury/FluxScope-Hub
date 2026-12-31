"""Shared desktop safety helpers. No GUI or service starts at import time."""
import os, sys, json, subprocess, socket, tempfile, shutil, re, hashlib, zipfile, urllib.request, urllib.error, time, secrets, threading
from pathlib import Path, PurePosixPath
ROOT=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
if not getattr(sys,'frozen',False):ROOT=ROOT.parent
REPO='jimjury/FluxScope-Hub'
_spawn_lock=threading.Lock()
def external_call(fn,*args,**kwargs):
    env=dict(kwargs.pop('env',os.environ));env.update(PYTHONIOENCODING='utf-8',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
    frozen=bool(getattr(sys,'frozen',False))
    if frozen:
        bundle=os.path.normcase(str(Path(sys._MEIPASS).resolve()))
        env['PATH']=os.pathsep.join(p for p in env.get('PATH','').split(os.pathsep) if not os.path.normcase(os.path.abspath(p)).startswith(bundle))
        env.pop('PYTHONHOME',None);env.pop('PYTHONPATH',None)
    if args and isinstance(args[0],(list,tuple)) and args[0]:
        executable=Path(str(args[0][0]));prefix=executable.parent
        if executable.name.lower() in ('python.exe','pythonw.exe'):
            if prefix.name.lower()=='scripts':prefix=prefix.parent
            base=prefix;cfg=prefix/'pyvenv.cfg'
            if cfg.is_file():
                for line in cfg.read_text(encoding='utf-8').splitlines():
                    if line.startswith('home = '):base=Path(line[7:].strip());break
            windows=Path(os.environ.get('SystemRoot','C:/Windows'))
            env['PATH']=os.pathsep.join(str(p) for p in (prefix,prefix/'Scripts',base,base/'Library/bin',base/'DLLs',windows/'System32',windows))
            env.pop('PYTHONHOME',None);env.pop('PYTHONPATH',None)
    kwargs['env']=env
    with _spawn_lock:
        if frozen and os.name=='nt':
            import ctypes
            dll=ctypes.WinDLL('kernel32');dll.SetDllDirectoryW.argtypes=[ctypes.c_wchar_p];dll.SetDllDirectoryW(None)
        try:return fn(*args,**kwargs)
        finally:
            if frozen and os.name=='nt':dll.SetDllDirectoryW(sys._MEIPASS)
def read_json(p,default=None):
    try:return json.loads(Path(p).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return default
def atom(p,data):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.new-')
    try:
        with os.fdopen(fd,'wb') as out:out.write(data)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def network(root):
    import ipaddress
    cfg=dict(resource_host='127.0.0.1',resource_port=8766,inference_port=8879,funnel_port=443)
    cfg.update(read_json(Path(root)/'private/network.json',{}))
    address=ipaddress.IPv4Address(cfg['resource_host'])
    if address.is_multicast or str(address)=='255.255.255.255':raise ValueError('无效监听 IP')
    for key in ('resource_port','inference_port','funnel_port'):
        value=cfg[key]
        if type(value) is not int or not 1024<=value<=65535:
            if key!='funnel_port' or value!=443:raise ValueError('端口必须为 1024–65535')
    if cfg['resource_port']==cfg['inference_port']:raise ValueError('两个本地端口不能相同')
    if cfg['funnel_port'] not in (443,8443,10000):raise ValueError('Funnel 仅支持 443、8443、10000')
    return cfg

def local_url(root,inference=False):
    cfg=network(root);host='127.0.0.1' if inference or cfg['resource_host']=='0.0.0.0' else cfg['resource_host']
    return 'http://'+host+':'+str(cfg['inference_port' if inference else 'resource_port'])

def services_open(root):
    cfg=network(root)
    host='127.0.0.1' if cfg['resource_host']=='0.0.0.0' else cfg['resource_host']
    resource=port_open(cfg['resource_port']) if host=='127.0.0.1' else port_open(cfg['resource_port'],host)
    return resource or port_open(cfg['inference_port'])

def port_open(port,host="127.0.0.1"):
    try:
        with socket.create_connection((host,port),timeout=.4):return True
    except OSError:return False
def hidden():
    return getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0

def service_log(root,key):
    names={'资源':'resource','推理':'inference'}
    return Path(root)/'private/service-logs'/(names[key]+'.log')

def background_service(root,key,py,args):
    """Services outlive the GUI; no inherited console, stdin or output pipe."""
    log=service_log(root,key);log.parent.mkdir(parents=True,exist_ok=True)
    options={'creationflags':hidden()|subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
    cfg=network(root);env=dict(os.environ);env['HUB_INFERENCE_PORT']=str(cfg['inference_port'])
    with log.open('ab',buffering=0) as output:
        return external_call(subprocess.Popen,[str(py),'-u','-B',*args],cwd=root,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,close_fds=True,env=env,**options)
def token(root):
    return (root/'private/read-token.txt').read_text(encoding='ascii').strip()
def rotate(root):
    if port_open(network(root)['resource_port']):raise RuntimeError('Stop resource service before rotating token.')
    value=secrets.token_urlsafe(32);atom(root/'private/read-token.txt',value.encode('ascii'));return value
def enable_compute(root):
    path=root/'private/compute-token.txt'
    if path.is_file():atom(root/'private/token-backups'/('compute-'+str(time.time_ns())+'.txt'),path.read_bytes())
    atom(path,secrets.token_urlsafe(32).encode('ascii'))
    atom(root/'private/compute-enable-status.json',json.dumps({'enabled':True,'updated':time.time()}).encode())
def probe(url,auth=None,timeout=10):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**k):raise ValueError('Redirect refused')
    h={'Authorization':'Bearer '+auth} if auth else {}
    start=time.monotonic()
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open(urllib.request.Request(url,headers=h),timeout=timeout) as r:
            raw=r.read(65537)
            if len(raw)>65536:raise ValueError('HEALTH_SIZE')
            return {'status':r.status,'ms':round((time.monotonic()-start)*1000),'body':json.loads(raw)}
    except urllib.error.HTTPError as e:return {'status':e.code,'ms':round((time.monotonic()-start)*1000)}
    except Exception as e:
        import diagnostics
        return {'status':0,'error':type(e).__name__,**diagnostics.exception_fields(e)}
def python_candidates(root):
    values=[os.environ.get('CONDA_PREFIX',''),str(Path.home()/'miniconda3'),str(Path.home()/'anaconda3'),'C:/miniconda3','F:/Anaconda']
    saved=read_json(root/'private/manager-settings.json',{}).get('python')
    paths=([Path(saved)] if saved else [])+[Path(p)/'python.exe' for p in values if p]
    exe=shutil.which('python')
    if exe:paths.append(Path(exe))
    paths += [p for base in list(paths) if base.parent.is_dir() for p in base.parent.glob('envs/*/python.exe')]
    return list(dict.fromkeys(str(p) for p in paths if p.is_file()))
def command(exe,args,root,timeout=30):
    p=external_call(subprocess.Popen,[str(exe),*args],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',creationflags=hidden())
    try:out,_=p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        import psutil
        try:
            children=psutil.Process(p.pid).children(recursive=True)
            for child in reversed(children):
                try:child.kill()
                except psutil.NoSuchProcess:pass
        except psutil.NoSuchProcess:pass
        p.kill();p.communicate(timeout=5)
        raise RuntimeError('进程超时，已停止本次操作及其子进程。')
    return p.returncode,out
def tailscale_executable():
    exe=shutil.which('tailscale') or str(Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Tailscale/tailscale.exe')
    return exe if Path(exe).is_file() else None

def tailscale(root):
    exe=tailscale_executable()
    if not exe:raise RuntimeError('Tailscale executable not found.')
    code,out=command(exe,['status','--json'],root)
    if code:raise RuntimeError('Tailscale status failed.')
    name=json.loads(out).get('Self',{}).get('DNSName','').rstrip('.')
    if not re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+\.ts\.net',name):raise RuntimeError('No valid Tailscale DNS name.')
    port=network(root)['funnel_port']
    return exe,'https://'+name+('' if port==443 else ':'+str(port))
def latest():
    req=urllib.request.Request('https://api.github.com/repos/'+REPO+'/commits/main',headers={'User-Agent':'FluxScope-Manager','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=20) as r:
        sha=json.load(r)['sha']
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('Invalid commit')
    return sha
def allowed_source(rel):
    # Only known source subtrees. Never overwrite imported assets/config, private,
    # builds, logs, reports, caches, archives, user runs or existing executables.
    if rel in ('START_VM.cmd','START_LOCAL.cmd','IMPORT_LOCAL.cmd','FLASH_BUILD.cmd','README.md','AGENTS.md','VERSION','CHANGELOG.md','runtime/main.py','runtime/requirements.txt','runtime/START.cmd','firmware/VERSION'):return True
    if any(p in ('..','.','__pycache__') for p in PurePosixPath(rel).parts):return False
    prefixes=('tools/','desktop/','firmware/main/','web/portal/','runtime/app/','runtime/web/','runtime/site/','runtime/browser/','runtime/models/','runtime/sdk/','runtime/tools/','runtime/docs/','docs/','tests/','.github/workflows/','cloud/','huawei/')
    if rel.startswith('firmware/') and '/' not in rel[len('firmware/'):] and re.fullmatch(r'firmware/(CMakeLists\.txt|partitions\.csv|sdkconfig\.[a-z]+)',rel):return True
    return rel.startswith(prefixes) and not rel.endswith(('.exe','.bin','.pt','.pth','.zip','.pyc','.env')) and not any(x in PurePosixPath(rel).parts for x in ('private','store','library','runs','cache','build','logs'))
def safe_dest(root,rel):
    dest=root.joinpath(*PurePosixPath(rel).parts)
    if not dest.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe target')
    # Windows junction/symlink parents must not redirect writes.
    if any(p.is_symlink() for p in [dest,*dest.parents] if p!=root and root in p.parents):raise ValueError('Symlink target refused')
    return dest
def apply_zip(root,z,sha):
    root=Path(root).resolve()
    if services_open(root) or project_services(root):raise RuntimeError('Stop both local services, including starting processes, before updating.')
    backup=root/'private'/'updates'/(time.strftime('%Y%m%d-%H%M%S')+'-'+sha[:8]+'-'+secrets.token_hex(3))
    backup.mkdir(parents=True);changes=[];planned=[]
    with zipfile.ZipFile(z) as archive:
        seen=set()
        for i in archive.infolist():
            if i.is_dir():continue
            parts=PurePosixPath(i.filename).parts
            if len(parts)<2 or i.filename.startswith('/') or '\\' in i.filename or '..' in parts or ':' in i.filename:raise ValueError('Unsafe ZIP entry')
            rel='/'.join(parts[1:])
            if not allowed_source(rel):continue
            if rel.casefold() in seen or i.file_size>32*1024**2:raise ValueError('Duplicate/oversized source')
            seen.add(rel.casefold());dest=safe_dest(root,rel);data=archive.read(i)
            if rel.endswith('.py'):compile(data,rel,'exec')
            planned.append((rel,dest,data))
        if not {'tools/start_vm.py','tools/share_vm.py','runtime/app/hub.py'}.issubset({p[0] for p in planned}):raise ValueError('Incomplete source update')
        metadata={name:(root/'private'/name).read_bytes() if (root/'private'/name).is_file() else None for name in ('installed-commit.txt','source-receipt.json')}
        try:
            for rel,dest,data in planned:
                existed=dest.is_file()
                if existed:
                    b=backup/'files'/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,b)
                changes.append({'path':rel,'existed':existed})
                atom(dest,data)
            atom(backup/'manifest.json',json.dumps(changes).encode())
            atom(root/'private/source-receipt.json',json.dumps({'schema':1,'revision':sha,'files':{rel:hashlib.sha256(data).hexdigest() for rel,_,data in planned}},sort_keys=True).encode())
            atom(root/'private/installed-commit.txt',sha.encode())
        except Exception:
            for change in reversed(changes):
                dest=safe_dest(root,change['path'])
                if change['existed']:atom(dest,(backup/'files'/change['path']).read_bytes())
                elif dest.exists():dest.unlink()
            for name,data in metadata.items():
                if data is None:(root/'private'/name).unlink(missing_ok=True)
                else:atom(root/'private'/name,data)
            raise
    return backup,len(changes)
def update(root,sha):
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('Invalid version')
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'source.zip'
        import releases
        with releases.request('https://codeload.github.com/'+REPO+'/zip/'+sha,timeout=60) as r,p.open('wb') as w:
            size=0
            for b in iter(lambda:r.read(65536),b''):
                size+=len(b)
                if size>100*1024**2:raise ValueError('Source archive exceeds limit')
                w.write(b)
        return apply_zip(root,p,sha)
def cleanup_cache(root):
    if services_open(root):raise RuntimeError('Stop services before cache maintenance.')
    d=root/'runtime/library/hub_parquet';report=read_json(d/'report.json',{})
    # Only retired generated v1 files, and abandoned conversion temp files.
    n=0
    for p in d.glob('*.v1.parquet'):
        if re.fullmatch(r'[a-f0-9]{64}\.v1\.parquet',p.name) and not p.is_symlink():
            n+=p.stat().st_size;p.unlink()
    return n,report

def owned_service(root,cmd,cwd):
    """Match only known project entry points and exact workspace paths."""
    root=Path(root).resolve()
    if not cmd or 'python' not in Path(cmd[0]).name.lower():return False
    for arg in cmd[1:]:
        if arg in ('-u','-B','-E','-I','-s','-S','-O','-OO'):continue
        if arg.startswith('-'):return False
        p=Path(arg)
        if p.name.lower() not in ('start_vm.py','share_vm.py','main.py','worker.py'):return False
        try:p=(Path(cwd)/p if not p.is_absolute() else p).resolve()
        except (OSError,ValueError):continue
        return p in (root/'tools/start_vm.py',root/'tools/share_vm.py',root/'runtime/main.py',root/'runtime/app/worker.py')
    return False
def project_services(root):
    """Rediscover exact project entry points, including services still starting."""
    import psutil
    result=[]
    for p in psutil.process_iter(['cmdline','cwd']):
        try:
            if owned_service(root,p.info['cmdline'],p.info['cwd']):result.append(p)
        except (psutil.NoSuchProcess,psutil.AccessDenied,OSError,ValueError):continue
    return result

def project_service_running(root,entry):
    import psutil
    expected={(Path(root)/entry).resolve()}
    if entry=='tools/share_vm.py':expected.add((Path(root)/'tools/start_vm.py').resolve())
    for p in project_services(root):
        try:
            for arg in p.cmdline()[1:]:
                candidate=Path(arg)
                if candidate.name not in ('share_vm.py','start_vm.py','main.py'):continue
                candidate=(Path(p.cwd())/candidate if not candidate.is_absolute() else candidate).resolve()
                if candidate in expected:return True
        except (psutil.NoSuchProcess,psutil.AccessDenied,OSError,ValueError):continue
    return False

def stop_project_listeners(root):
    """Keep the old helper name; stop verified services even before port binding."""
    import psutil
    parents=project_services(root);processes={p.pid:p for p in parents}
    for p in parents:
        try:
            for child in p.children(recursive=True):processes[child.pid]=child
        except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    for p in reversed(list(processes.values())):
        try:p.terminate()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(list(processes.values()),timeout=8)
    for p in alive:
        try:p.kill()
        except psutil.NoSuchProcess:pass
    if alive:psutil.wait_procs(alive,timeout=3)
    stopped=[p.pid for p in parents if not p.is_running()]
    return stopped

def own_funnel(config,root=None):
    cfg=network(root or ROOT);port=str(cfg['funnel_port']);target=local_url(root or ROOT)
    tcp,web,allowed=(config.get(k) or {} for k in ('TCP','Web','AllowFunnel'))
    if any(v for k,v in config.items() if k not in ('TCP','Web','AllowFunnel')):raise RuntimeError('存在其他 Tailscale 配置，未作修改。')
    if not tcp and not web and not allowed:return None
    if tcp!={port:{'HTTPS':True}} or len(web)!=1:raise RuntimeError('存在其他端口转发，未作修改。')
    host,site=next(iter(web.items()));handlers=site.get('Handlers') or {}
    if not re.fullmatch(r'[A-Za-z0-9.-]+\.ts\.net:'+port,host) or set(site)!={'Handlers'} or set(handlers)!={'/'} or handlers['/'] not in ({'Proxy':target},{'Proxy':'http://localhost:'+str(cfg['resource_port'])}):raise RuntimeError('存在其他网站转发，未作修改。')
    if any(key!=host for key in allowed):raise RuntimeError('存在其他公网映射，未作修改。')
    return host
def set_funnel(root,enabled):
    if enabled and network(root)['resource_host'] not in ('127.0.0.1','0.0.0.0'):raise RuntimeError('Funnel 需要回环目标；请将资源监听 IP 设置为 127.0.0.1 或 0.0.0.0。')
    exe,_=tailscale(root);code,out=command(exe,['funnel','status','--json'],root)
    if code:raise RuntimeError('无法读取 Funnel 配置。')
    old=json.loads(out or '{}');host=own_funnel(old,root)
    if not enabled and host is None:return ''
    if enabled and probe(local_url(root)+'/health').get('body',{}).get('service')!='FluxScope resource gateway':raise RuntimeError('请先启动本项目资源服务。')
    atom(root/'private'/('funnel-before-'+str(time.time_ns())+'.json'),json.dumps(old).encode())
    port=str(network(root)['funnel_port']);args=['funnel','--bg','--https='+port,local_url(root)] if enabled else ['funnel','--https='+port,'off']
    code,_=command(exe,args,root,30)
    if code:raise RuntimeError('Funnel 操作失败，请检查授权。')
    code,out=command(exe,['funnel','status','--json'],root)
    if code:raise RuntimeError('无法确认 Funnel 状态。')
    new=json.loads(out or '{}');host=own_funnel(new,root);active=host is not None and bool(new.get('AllowFunnel',{}).get(host))
    if active!=enabled:raise RuntimeError('Funnel 状态与预期不符。')
    return 'https://'+(host.rsplit(':',1)[0] if port=='443' else host) if active else ''

def disable_project_funnel(root):
    if not tailscale_executable():return False
    set_funnel(root,False);return True
