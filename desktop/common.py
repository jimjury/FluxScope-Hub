"""Shared desktop safety helpers. No GUI or service starts at import time."""
import os, sys, json, subprocess, socket, tempfile, shutil, re, hashlib, zipfile, urllib.request, urllib.error, time, secrets
from pathlib import Path, PurePosixPath
ROOT=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
if not getattr(sys,'frozen',False):ROOT=ROOT.parent
REPO='jimjury/FluxScope-Hub'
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
def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.4):return True
    except OSError:return False
def hidden():
    return getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0
def token(root):
    return (root/'private/read-token.txt').read_text(encoding='ascii').strip()
def rotate(root):
    if port_open(8766):raise RuntimeError('Stop resource service before rotating token.')
    value=secrets.token_urlsafe(32);atom(root/'private/read-token.txt',value.encode('ascii'));return value
def probe(url,auth=None):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**k):raise ValueError('Redirect refused')
    h={'Authorization':'Bearer '+auth} if auth else {}
    opener=urllib.request.build_opener(NoRedirect())
    start=time.monotonic()
    try:
        with opener.open(urllib.request.Request(url,headers=h),timeout=10) as r:
            return {'status':r.status,'ms':round((time.monotonic()-start)*1000),'body':json.loads(r.read(65536))}
    except urllib.error.HTTPError as e:return {'status':e.code,'ms':round((time.monotonic()-start)*1000)}
    except Exception as e:return {'status':0,'error':type(e).__name__}
def python_candidates(root):
    values=[os.environ.get('CONDA_PREFIX',''),str(Path.home()/'miniconda3'),str(Path.home()/'anaconda3'),'C:/miniconda3','F:/Anaconda']
    paths=[Path(p)/'python.exe' for p in values if p]
    exe=shutil.which('python')
    if exe:paths.append(Path(exe))
    paths += [p for base in list(paths) if base.parent.is_dir() for p in base.parent.glob('envs/*/python.exe')]
    return list(dict.fromkeys(str(p) for p in paths if p.is_file()))
def command(exe,args,root,timeout=30):
    p=subprocess.run([str(exe),*args],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',timeout=timeout,creationflags=hidden())
    return p.returncode,p.stdout
def tailscale(root):
    exe=shutil.which('tailscale') or str(Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Tailscale/tailscale.exe')
    if not Path(exe).is_file():raise RuntimeError('Tailscale executable not found.')
    code,out=command(exe,['status','--json'],root)
    if code:raise RuntimeError('Tailscale status failed.')
    name=json.loads(out).get('Self',{}).get('DNSName','').rstrip('.')
    if not re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+\.ts\.net',name):raise RuntimeError('No valid Tailscale DNS name.')
    return exe,'https://'+name
def latest():
    req=urllib.request.Request('https://api.github.com/repos/'+REPO+'/commits/main',headers={'User-Agent':'FluxScope-Manager','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=20) as r:
        sha=json.load(r)['sha']
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('Invalid commit')
    return sha
def allowed_source(rel):
    # Only known source subtrees. Never overwrite imported assets/config, private,
    # builds, logs, reports, caches, archives, user runs or existing executables.
    if rel in ('START_VM.cmd','START_LOCAL.cmd','IMPORT_LOCAL.cmd','FLASH_BUILD.cmd','README.md','AGENTS.md','runtime/main.py','runtime/requirements.txt','runtime/START.cmd'):return True
    if any(p in ('..','.','__pycache__') for p in PurePosixPath(rel).parts):return False
    prefixes=('tools/','desktop/','firmware/main/','web/portal/','runtime/app/','runtime/web/','runtime/site/','runtime/browser/','runtime/models/','runtime/tools/','runtime/docs/','docs/','tests/','.github/workflows/','cloud/')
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
    if port_open(8766) or port_open(8879):raise RuntimeError('Stop both local services before updating.')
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
        try:
            for rel,dest,data in planned:
                existed=dest.is_file()
                if existed:
                    b=backup/'files'/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,b)
                changes.append({'path':rel,'existed':existed})
                atom(dest,data)
            atom(backup/'manifest.json',json.dumps(changes).encode())
            atom(root/'private/installed-commit.txt',sha.encode())
        except Exception:
            for change in reversed(changes):
                dest=safe_dest(root,change['path'])
                if change['existed']:atom(dest,(backup/'files'/change['path']).read_bytes())
                elif dest.exists():dest.unlink()
            raise
    return backup,len(changes)
def update(root,sha):
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('Invalid version')
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'source.zip'
        with urllib.request.urlopen('https://codeload.github.com/'+REPO+'/zip/'+sha,timeout=60) as r,p.open('wb') as w:
            size=0
            for b in iter(lambda:r.read(65536),b''):
                size+=len(b)
                if size>100*1024**2:raise ValueError('Source archive exceeds limit')
                w.write(b)
        return apply_zip(root,p,sha)
def cleanup_cache(root):
    if port_open(8766) or port_open(8879):raise RuntimeError('Stop services before cache maintenance.')
    d=root/'runtime/library/hub_parquet';report=read_json(d/'report.json',{})
    # Only retired generated v1 files, and abandoned conversion temp files.
    n=0
    for p in d.glob('*.v1.parquet'):
        if re.fullmatch('[a-f0-9]{64}\.v1\.parquet',p.name) and not p.is_symlink():
            n+=p.stat().st_size;p.unlink()
    return n,report

def owned_service(root,cmd,cwd):
    """Match only known project entry points and exact workspace paths."""
    root=Path(root).resolve()
    if not cmd or 'python' not in Path(cmd[0]).name.lower():return False
    for arg in cmd[1:]:
        p=Path(arg)
        if p.name.lower() not in ('start_vm.py','share_vm.py','main.py'):continue
        try:p=(Path(cwd)/p if not p.is_absolute() else p).resolve()
        except (OSError,ValueError):continue
        if p in (root/'tools/start_vm.py',root/'tools/share_vm.py',root/'runtime/main.py'):return True
    return False
def stop_project_listeners(root):
    import psutil
    stopped=[]
    for con in psutil.net_connections(kind='tcp'):
        if con.status!=psutil.CONN_LISTEN or not con.laddr or con.laddr.port not in (8766,8879) or not con.pid:continue
        try:
            p=psutil.Process(con.pid)
            if not owned_service(root,p.cmdline(),p.cwd()):continue
            children=[c for c in p.children(recursive=True) if owned_service(root,c.cmdline(),c.cwd())]
            for c in children:c.terminate()
            p.terminate();p.wait(timeout=10);stopped.append(con.pid)
        except (psutil.NoSuchProcess,psutil.AccessDenied,psutil.TimeoutExpired):continue
    return stopped
