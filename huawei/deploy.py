"""Root-only deployment controller invoked through authenticated SSH, never via public API."""
import argparse, hashlib, ipaddress, json, os, pwd, re, secrets, shutil, socket, ssl, subprocess, sys, tempfile, time, zipfile, fcntl, http.client
from pathlib import Path, PurePosixPath
APP=Path('/opt/fluxscope-huawei')
STATE=Path('/var/lib/fluxscope-huawei')
STAGE=Path('/root/.fluxscope-huawei-staging')
USER='fluxscope-huawei'
UNIT='fluxscope-huawei.service'
UNITFILE=Path('/etc/systemd/system')/UNIT
TIMER='fluxscope-huawei-renew.timer'
COMPUTE='fluxscope-huawei-inference.service'
COMPUTE_PORT=18879
COMPUTE_ENV=APP/'compute-venv'
PREFIX='FluxScope-Hub/'
REQUIRED={'huawei/compatibility.json','huawei/gateway.py','huawei/deploy.py','tools/share_vm.py','tools/remote_compute.py','tools/import_local_archive.py','tools/prepare_cache.py','cloud/catalog_store.py','web/portal/resources.html','web/portal/resources.js','web/portal/portal.css','web/portal/cloud-client.js'}
REQUIRED |= {'desktop/versions/source','huawei/access_admin.py','tools/access_registry.py','tools/access_gateway.py','runtime/app/diagnostics.py','runtime/app/service_identity.py','huawei/launch.py','VERSION','tools/browser_assets.py','tools/ota_mirror.py','tools/ota_package.py','web/portal/pc.html','web/portal/pc.js','runtime/site/index.html','runtime/site/app.js','runtime/site/bridge.js','runtime/site/gru-worker.js','runtime/site/style.css','runtime/site/parquet-worker.js','runtime/main.py','runtime/app/server.py','runtime/app/storage.py','runtime/models/network.py'}
ALLOWED=set(REQUIRED)|{'web/portal/compute.html','web/portal/compute.js'}
def allowed(rel):
    p=PurePosixPath(rel)
    if rel in ALLOWED or rel in ('VERSION','firmware/VERSION','runtime/main.py','desktop/versions/source'):return True
    if p.is_absolute() or any(x in p.parts for x in ('..','.','private','library','runs','__pycache__','Archive','cache','logs','reports')):return False
    return rel.startswith(('tools/','huawei/','cloud/','runtime/site/','runtime/app/','runtime/models/','runtime/web/','runtime/browser/','runtime/sdk/','runtime/tools/','runtime/docs/','web/portal/')) and p.suffix in ('.py','.html','.js','.css','.json','.svg','.txt','.md','.csv','.wasm')

def run(*args,timeout=120,check=True):
    # Recover once only when this explicit action hits our own systemd budget.
    # Fresh/unloaded units and ordinary service failures never reset the budget.
    owned=len(args)==3 and args[0]=='systemctl' and args[1] in ('start','restart') and args[2] in (UNIT,COMPUTE)
    command=[str(x) for x in args]
    result=subprocess.run(command,check=False if owned else check,timeout=timeout)
    if owned and result.returncode:
        reason=subprocess.run(['systemctl','show',str(args[2]),'--property=Result','--value'],capture_output=True,text=True,check=False,timeout=20)
        if reason.returncode==0 and reason.stdout.strip()=='start-limit-hit':
            subprocess.run(['systemctl','reset-failed',str(args[2])],check=True,timeout=20)
            return subprocess.run(command,check=check,timeout=timeout)
        if check:result.check_returncode()
    return result
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def atomic(path,data,mode=0o600,group=None):
    path=Path(path);fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,mode)
        if group is not None:os.chown(tmp,0,group)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def write_json(path,data,group=None):atomic(path,json.dumps(data,ensure_ascii=False).encode(),0o640 if group is not None else 0o600,group)
def config():return json.loads((STATE/'config.json').read_text())
def set_config(c):write_json(STATE/'config.json',c,pwd.getpwnam(USER).pw_gid)
def active():return subprocess.run(['systemctl','is-active','--quiet',UNIT],timeout=15).returncode==0
def compute_enabled():return (STATE/'compute-token.txt').is_file()
def compute_active():return subprocess.run(['systemctl','is-active','--quiet',COMPUTE],timeout=15).returncode==0
def installed():return UNITFILE.is_file() and 'FluxScope Huawei isolated gateway' in UNITFILE.read_text()
def verify_port():
    with socket.socket() as s:
        s.bind(('0.0.0.0',8766))
def stage_file(path,expected):
    p=Path(path)
    if p.parent!=STAGE or not re.fullmatch(r'[a-f0-9]{32}\.zip',p.name) or p.is_symlink() or not p.is_file():raise ValueError('Invalid staged file')
    if not re.fullmatch('[0-9a-f]{64}',expected) or sha(p)!=expected:raise ValueError('Upload SHA256 mismatch')
    return p
def extract_source(archive,target):
    with zipfile.ZipFile(archive) as z:
        members={};seen=set()
        for i in z.infolist():
            if i.is_dir():continue
            p=PurePosixPath(i.filename)
            if not i.filename.startswith(PREFIX) or '\\' in i.filename or p.is_absolute() or '..' in p.parts:raise ValueError('Invalid source archive path')
            rel=i.filename[len(PREFIX):]
            if not allowed(rel):continue
            if rel in seen or i.file_size>8*1024**2 or (i.external_attr>>16)&0o170000==0o120000:raise ValueError('Invalid source entry')
            seen.add(rel);members[rel]=i
        if not REQUIRED.issubset(members):raise ValueError('Incomplete Huawei source package')
        for rel,i in members.items():
            dst=target/rel;dst.parent.mkdir(parents=True,exist_ok=True)
            for parent in dst.parents:
                if parent==target.parent:break
                parent.chmod(0o755)
            data=z.read(i)
            if rel.endswith('.py'):compile(data,rel,'exec')
            dst.write_bytes(data);dst.chmod(0o644)
def prepare_dirs():
    try:u=pwd.getpwnam(USER)
    except KeyError:
        run('useradd','--system','--user-group','--home-dir',str(STATE),'--shell','/usr/sbin/nologin',USER)
        u=pwd.getpwnam(USER)
    if u.pw_uid==0:raise RuntimeError('Refuse root gateway')
    for p in (APP,APP/'releases',STATE,STATE/'tls',STATE/'runtime',STATE/'runtime/config',STATE/'runtime/library',STATE/'runtime/Archive'):
        if p.is_symlink():raise ValueError('Unexpected symlink: '+str(p))
        p.mkdir(parents=True,exist_ok=True)
    APP.chmod(0o755);(APP/'releases').chmod(0o755)
    STATE.chmod(0o750);os.chown(STATE,0,u.pw_gid)
    for p in (STATE/'runtime',STATE/'runtime/config',STATE/'runtime/library',STATE/'runtime/Archive'):
        p.chmod(0o750);os.chown(p,u.pw_uid,u.pw_gid)
    cat=STATE/'runtime/config/catalog.json'
    if not cat.exists():
        atomic(cat,b'{"models":[],"weights":[],"datasets":[]}',0o640,u.pw_gid);os.chown(cat,u.pw_uid,u.pw_gid)
    if not (STATE/'read-token.txt').exists():atomic(STATE/'read-token.txt',secrets.token_urlsafe(32).encode(),0o640,u.pw_gid)
    # Metrics file must be replaceable by the service; keep secrets outside it.
    m=STATE/'metrics';m.mkdir(exist_ok=True);m.chmod(0o750);os.chown(m,u.pw_uid,u.pw_gid)
    return u
def certificates(ip,force=False):
    u=pwd.getpwnam(USER);d=STATE/'tls';d.chmod(0o750);os.chown(d,0,u.pw_gid)
    ca=d/'ca.pem';key=d/'ca.key'
    if ca.exists()!=key.exists():raise RuntimeError('Incomplete existing CA; restore it, do not regenerate silently')
    if not ca.exists():
        if (d/'leaf').exists():raise RuntimeError('Existing leaf without root CA')
        with tempfile.TemporaryDirectory(dir=d) as td:
            t=Path(td)
            run('openssl','req','-x509','-newkey','rsa:2048','-nodes','-sha256','-days','3650','-keyout',t/'ca.key','-out',t/'ca.pem','-subj','/CN=FluxScope Huawei private CA','-addext','basicConstraints=critical,CA:TRUE,pathlen:0','-addext','keyUsage=critical,keyCertSign,cRLSign')
            atomic(key,(t/'ca.key').read_bytes(),0o600);atomic(ca,(t/'ca.pem').read_bytes(),0o644)
    leaf=d/'leaf'
    if leaf.exists() and not force:
        valid=subprocess.run(['openssl','x509','-checkend','2592000','-noout','-in',str(leaf/'server.pem')],stdout=subprocess.DEVNULL).returncode==0
        valid_ip=subprocess.run(['openssl','verify','-CAfile',str(ca),'-verify_ip',ip,str(leaf/'server.pem')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
        if valid and valid_ip:return False
    new=d/('leaf-'+secrets.token_hex(8));new.mkdir(mode=0o750);new.chmod(0o750);os.chown(new,0,u.pw_gid)
    try:
        run('openssl','req','-new','-newkey','rsa:2048','-nodes','-keyout',new/'server.key','-out',new/'server.csr','-subj','/CN='+ip)
        (new/'ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:'+ip+'\n')
        run('openssl','x509','-req','-in',new/'server.csr','-CA',ca,'-CAkey',key,'-CAserial',d/'ca.srl','-CAcreateserial','-days','365','-sha256','-extfile',new/'ext','-out',new/'server.pem')
        run('openssl','verify','-CAfile',ca,'-verify_ip',ip,new/'server.pem')
        (new/'server.pem').chmod(0o644)
        (new/'server.csr').unlink();(new/'ext').unlink()
        (new/'server.key').chmod(0o640);os.chown(new/'server.key',0,u.pw_gid)
        link=d/'.leaf-new';link.unlink(missing_ok=True);link.symlink_to(new.name);os.replace(link,leaf)
        return True
    except Exception:
        shutil.rmtree(new,ignore_errors=True);raise
def health(timeout=100,legacy_rollback=False):
    cfg=config();ctx=ssl.create_default_context(cafile=str(STATE/'tls/ca.pem'))
    deadline=time.monotonic()+timeout;last=''
    while time.monotonic()<deadline:
        try:
            # TCP to loopback, verify TLS against the configured public IP.
            with socket.create_connection(('127.0.0.1',8766),timeout=3) as raw,ctx.wrap_socket(raw,server_hostname=cfg['ip']) as s:
                token=(STATE/'read-token.txt').read_text().strip()
                endpoint='/api/resources?group=summary' if legacy_rollback else '/health'
                s.sendall(('GET '+endpoint+' HTTP/1.1\r\nHost: '+cfg['ip']+'\r\nAuthorization: Bearer '+token+'\r\nConnection: close\r\n\r\n').encode('ascii'))
                response=http.client.HTTPResponse(s);response.begin()
                if response.status!=200:raise RuntimeError('Health HTTP '+str(response.status))
                result=json.loads(response.read(1024*1024))
                if legacy_rollback:
                    if not isinstance(result.get('counts'),dict) or set(result['counts'])!={'models','datasets','weights'}:raise RuntimeError('Legacy resource contract mismatch')
                    result.update(status='ok',identity_status='LEGACY_UNVERIFIED');return result
                sys.path.insert(0,str(APP/'current/runtime'))
                from app import service_identity
                if service_identity.compare((APP/'current').resolve(),'resource',{'status':200,'body':result})!='CURRENT':raise RuntimeError('Resource service identity mismatch')
                metrics=STATE/'metrics/metrics.json'
                result['counts']=json.loads(metrics.read_text()).get('counts',{})
                result['compute_enabled']=compute_enabled()
                return result
        except Exception as e:last=type(e).__name__;time.sleep(.5)
    raise RuntimeError('Local authenticated TLS health failed: '+last)
def link_current(sha_value):
    tmp=APP/'.current-new';tmp.unlink(missing_ok=True);tmp.symlink_to('releases/'+sha_value);os.replace(tmp,APP/'current')
def install_unit():
    if UNITFILE.exists() and not installed():raise RuntimeError('Unowned service name collision')
    atomic(UNITFILE,('''[Unit]
Description=FluxScope Huawei isolated gateway
After=network-online.target
[Service]
Type=simple
User=fluxscope-huawei
Group=fluxscope-huawei
WorkingDirectory=/opt/fluxscope-huawei/current
ExecStart=/usr/bin/python3 -B /opt/fluxscope-huawei/current/huawei/gateway.py --state /var/lib/fluxscope-huawei
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/fluxscope-huawei/runtime /var/lib/fluxscope-huawei/metrics
UMask=0027
MemoryMax=384M
TasksMax=32
[Install]
WantedBy=multi-user.target
''').encode(),0o644)
    renew=Path('/etc/systemd/system/fluxscope-huawei-renew.service');timer=Path('/etc/systemd/system')/TIMER
    atomic(renew,b'[Unit]\nDescription=FluxScope Huawei leaf certificate maintenance\n[Service]\nType=oneshot\nExecStart=/usr/bin/python3 -B /opt/fluxscope-huawei/current/huawei/deploy.py renew\n',0o644)
    atomic(timer,b'[Unit]\nDescription=FluxScope Huawei certificate check\n[Timer]\nOnCalendar=daily\nPersistent=true\nRandomizedDelaySec=1800\n[Install]\nWantedBy=timers.target\n',0o644)
    compute_unit=Path('/etc/systemd/system')/COMPUTE
    if compute_unit.exists() and 'FluxScope Huawei constrained CPU inference' not in compute_unit.read_text():raise RuntimeError('Unowned inference unit collision')
    atomic(compute_unit,('''[Unit]
Description=FluxScope Huawei constrained CPU inference
After=network-online.target
[Service]
Type=simple
User=fluxscope-huawei
Group=fluxscope-huawei
WorkingDirectory=/opt/fluxscope-huawei/current/runtime
Environment=FLUXSCOPE_DATA_ROOT=/var/lib/fluxscope-huawei/runtime
Environment=OMP_NUM_THREADS=1
Environment=MKL_NUM_THREADS=1
Environment=OPENBLAS_NUM_THREADS=1
ExecStart=/opt/fluxscope-huawei/compute-venv/bin/python -B /opt/fluxscope-huawei/current/runtime/main.py serve --no-browser --port 18879
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/fluxscope-huawei/runtime
UMask=0027
MemoryMax=768M
CPUQuota=100%
TasksMax=48
[Install]
WantedBy=multi-user.target
''').encode(),0o644)
    run('systemctl','daemon-reload')
def install(archive,expected,commit,ip):
    archive=stage_file(archive,expected);ip=str(ipaddress.IPv4Address(ip))
    if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Invalid release commit')
    old=(APP/'current').resolve().name if (APP/'current').is_symlink() else None
    if old and not installed():raise RuntimeError('Unowned installation directory')
    if not old:
        if UNITFILE.exists() or (APP/'current').exists() or APP.exists() or STATE.exists():raise RuntimeError('Existing service/directory; inspect manually')
        verify_port()
    prepare_dirs()
    c=config() if (STATE/'config.json').exists() else {'ip':ip,'port':8766,'bind':'127.0.0.1'}
    if c['ip']!=ip:raise RuntimeError('Existing public IP differs; migration must be explicit')
    set_config(c);certificates(ip)
    target=APP/'releases'/commit
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=APP/'releases') as d:
            out=Path(d)/'source';out.mkdir();extract_source(archive,out)
            # Root-owned immutable program files; service account reads only.
            out.chmod(0o755);out.rename(target)
    else:
        with tempfile.TemporaryDirectory(dir=APP/'releases') as d:
            out=Path(d)/'check';out.mkdir();extract_source(archive,out)
            if any(sha(out/p)!=sha(target/p) for p in REQUIRED):raise RuntimeError('Existing release differs; refuse overwrite')
    was_running=active();was_compute=compute_active()
    if was_compute:run('systemctl','stop',COMPUTE)
    link_current(commit)
    try:
        install_unit()
        if compute_enabled():run('systemctl','start',COMPUTE);compute_health()
        run('systemctl','restart',UNIT);health();run('systemctl','enable',UNIT);run('systemctl','enable','--now',TIMER)
        if old and old!=commit:atomic(APP/'previous',old.encode())
    except Exception:
        if compute_active():run('systemctl','stop',COMPUTE,check=False)
        if old:
            link_current(old)
            if was_compute:run('systemctl','start',COMPUTE,check=False)
            if was_running:run('systemctl','restart',UNIT,check=False)
            else:run('systemctl','stop',UNIT,check=False)
        else:
            run('systemctl','stop',UNIT,check=False)
            # Keep the failed candidate for a safe retry after inspection; no data removal.
        raise
    print('Installed and local TLS health verified:',commit)
def import_archive(archive,expected):
    p=stage_file(archive,expected);u=pwd.getpwnam(USER);rt=STATE/'runtime'
    # Copy privately for the unprivileged importer; never expose /root.
    incoming=STATE/'incoming';incoming.mkdir(exist_ok=True);incoming.chmod(0o750);os.chown(incoming,0,u.pw_gid)
    fd,tmp=tempfile.mkstemp(dir=incoming,suffix='.zip');os.close(fd)
    was=active();was_compute=compute_active()
    try:
        shutil.copyfile(p,tmp);os.chown(tmp,0,u.pw_gid);os.chmod(tmp,0o640)
        if was:run('systemctl','stop',UNIT)
        if was_compute:run('systemctl','stop',COMPUTE)
        code='import sys;from pathlib import Path;sys.path.insert(0,"/opt/fluxscope-huawei/current/tools");import import_local_archive as m;m.ROOT=Path("/var/lib/fluxscope-huawei/runtime");m.main(sys.argv[1])'
        run('runuser','-u',USER,'--','/usr/bin/python3','-B','-c',code,tmp,timeout=1800)
    finally:
        Path(tmp).unlink(missing_ok=True)
        if was_compute:run('systemctl','start',COMPUTE);compute_health()
        if was:run('systemctl','start',UNIT);health()
def status():
    c=config();m=STATE/'metrics/metrics.json'
    print(json.dumps({'installed':installed(),'active':active(),'commit':(APP/'current').resolve().name,'version':(APP/'current/desktop/versions/source').read_text().strip() if (APP/'current/desktop/versions/source').is_file() else 'legacy','compute':compute_enabled(),'public':c['bind']=='0.0.0.0','url':'https://'+c['ip']+':8766','metrics':json.loads(m.read_text()) if m.exists() else {}},ensure_ascii=False))
def profile():
    c=config()
    print(json.dumps({'protocol':1,'url':'https://'+c['ip']+':8766','token':(STATE/'read-token.txt').read_text().strip(),'ca_pem':(STATE/'tls/ca.pem').read_text()},ensure_ascii=False))
def change_bind(bind):
    c=config();old=c.copy();c['bind']=bind;set_config(c)
    try:run('systemctl','restart',UNIT);health()
    except Exception:set_config(old);run('systemctl','restart',UNIT,check=False);raise
def access_state_requires_protocol():
    if not (STATE/'runtime/access-control.sqlite3').is_file():return False
    import base64
    payload=base64.b64encode(json.dumps({'method':'compatibility','args':[],'kwargs':{}}).encode()).decode('ascii')
    raw=subprocess.check_output(['runuser','-u',USER,'--','/usr/bin/python3','-B',str(APP/'current/huawei/access_admin.py'),str(STATE),payload],timeout=20)
    value=json.loads(raw)
    if value.get('state_schema')!=1 or value.get('access_protocol')!=1 or type(value.get('required')) is not bool:raise RuntimeError('无法核验当前访问授权状态，已停止回滚。')
    return value['required']

def check_rollback_access(target):
    if not access_state_requires_protocol():return
    try:
        path=target/'huawei/compatibility.json'
        if path.is_symlink() or path.stat().st_size>4096:raise ValueError('Invalid compatibility record')
        value=json.loads(path.read_text())
        if not isinstance(value,dict) or value.get('schema')!=1 or value.get('state_schema')!=1 or value.get('access_protocol')!=1:raise ValueError('Unsupported access state')
    except (OSError,ValueError,TypeError) as error:
        raise RuntimeError('上一版不支持当前客户端授权，无法回退；请使用兼容的服务器版本。') from error

def rollback():
    previous=(APP/'previous').read_text().strip()
    if not re.fullmatch('[0-9a-f]{40}',previous) or not (APP/'releases'/previous).is_dir():raise RuntimeError('No previous release')
    if compute_enabled() and not (APP/'releases'/previous/'huawei/launch.py').is_file():raise RuntimeError('Disable cloud inference before rolling back to a legacy release')
    check_rollback_access(APP/'releases'/previous)
    legacy_rollback=not (APP/'releases'/previous/'huawei/compatibility.json').is_file()
    current=(APP/'current').resolve().name;was_compute=compute_active()
    if was_compute:run('systemctl','stop',COMPUTE)
    link_current(previous)
    try:
        if was_compute:run('systemctl','start',COMPUTE);compute_health()
        run('systemctl','restart',UNIT);health(legacy_rollback=legacy_rollback);atomic(APP/'previous',current.encode())
    except Exception:
        link_current(current)
        if was_compute:run('systemctl','restart',COMPUTE,check=False)
        run('systemctl','restart',UNIT,check=False);raise
def prepare_parquet():
    # Explicit opt-in: isolate data-format dependencies and cap cache-worker resources.
    env=APP/'cache-venv'
    old_mask=os.umask(0o022)
    try:
        if not (env/'bin/python').is_file():
            run('/usr/bin/python3','-m','venv',env,timeout=120)
        run(env/'bin/python','-m','pip','install','--disable-pip-version-check','pandas>=2.2,<3','pyarrow>=17,<24','psutil>=5.9,<8',timeout=900)
    finally:os.umask(old_mask)
    was=active()
    try:
        if was:run('systemctl','stop',UNIT)
        run('systemd-run','--wait','--pipe','--collect','--uid='+USER,'--property=MemoryMax=512M','--property=CPUQuota=100%','--property=RuntimeMaxSec=1800','--setenv=OMP_NUM_THREADS=1','--setenv=OPENBLAS_NUM_THREADS=1',env/'bin/python','-B',APP/'current/tools/prepare_cache.py','--runtime',STATE/'runtime',timeout=1850)
    finally:
        if was:run('systemctl','start',UNIT);health()
def compute_health(timeout=30):
    import urllib.request
    if not compute_active():raise RuntimeError('Dedicated inference service is not active')
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            with op.open('http://127.0.0.1:18879/api/bootstrap',timeout=2) as r:
                value=json.loads(r.read(8*1024**2))
                if isinstance(value.get('catalog'),dict) and value.get('token'):return
        except Exception:time.sleep(.5)
    raise RuntimeError('Local CPU service failed health check')
def enable_compute():
    if compute_enabled() and compute_active():compute_health();return
    if not compute_active():
        with socket.socket() as s:s.bind(('127.0.0.1',COMPUTE_PORT))
    if shutil.disk_usage(APP).free<3*1024**3:raise RuntimeError('At least 3 GiB free for isolated CPU environment required')
    old_mask=os.umask(0o022)
    try:
        if not (COMPUTE_ENV/'bin/python').is_file():run('/usr/bin/python3','-m','venv',COMPUTE_ENV,timeout=120)
        env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
        subprocess.run([str(COMPUTE_ENV/'bin/python'),'-m','pip','install','--disable-pip-version-check','torch==2.15.0','--index-url','https://download.pytorch.org/whl/cpu'],env=env,check=True,timeout=1200)
        subprocess.run([str(COMPUTE_ENV/'bin/python'),'-m','pip','install','--disable-pip-version-check','numpy','pandas','psutil','pyarrow'],env=env,check=True,timeout=900)
        run(COMPUTE_ENV/'bin/python','-c','import torch,pandas,pyarrow,psutil',timeout=60)
    finally:os.umask(old_mask)
    old=(STATE/'compute-token.txt').read_bytes() if compute_enabled() else None
    try:
        atomic(STATE/'compute-token.txt',old or secrets.token_urlsafe(32).encode(),0o640,pwd.getpwnam(USER).pw_gid)
        run('systemctl','enable','--now',COMPUTE);compute_health()
        run('systemctl','restart',UNIT);assert health()['compute_enabled']
    except Exception:
        if old is None:(STATE/'compute-token.txt').unlink(missing_ok=True)
        run('systemctl','disable','--now',COMPUTE,check=False);run('systemctl','restart',UNIT,check=False);raise
def disable_compute():
    (STATE/'compute-token.txt').unlink(missing_ok=True)
    run('systemctl','disable','--now',COMPUTE)
    if active():run('systemctl','restart',UNIT);health()
def compute_token():
    if not compute_enabled():raise RuntimeError('Remote compute disabled')
    print((STATE/'compute-token.txt').read_text().strip())
def import_ota(archive,expected):
    source=stage_file(archive,expected)
    sys.path.insert(0,str(APP/'current/tools'))
    import ota_mirror as mirror
    names=set(mirror.FILES)|{'firmware-release.txt'}
    with zipfile.ZipFile(source) as z:
        if set(z.namelist())!=names or len(z.infolist())!=len(names):raise ValueError('OTA_MIRROR_ARCHIVE')
        for entry in z.infolist():
            limit=63 if entry.filename=='firmware-release.txt' else mirror.FILES[entry.filename]
            if not 0<entry.file_size<=limit or (entry.external_attr>>16)&0o170000==0o120000:raise ValueError('OTA_MIRROR_SIZE')
        def reader(url,limit):
            name=url.rsplit('/',1)[-1]
            if name not in names:raise ValueError('OTA_MIRROR_PATH')
            data=z.read(name)
            if len(data)>limit:raise ValueError('OTA_MIRROR_SIZE')
            return data
        mirror_root=STATE/'ota-mirror'
        tag=mirror.sync(mirror_root,reader=reader,channel='huawei')
        group=pwd.getpwnam(USER).pw_gid
        for path in [mirror_root,*mirror_root.rglob('*')]:
            os.chown(path,0,group);path.chmod(0o750 if path.is_dir() else 0o640)
        print('固件镜像已同步：'+tag)

def main():
    if os.geteuid()!=0:raise SystemExit('Run through authorized root SSH')
    os.umask(0o077)
    p=argparse.ArgumentParser();p.add_argument('action',choices=['install','import','status','profile','start','stop','restart','publish','private','rollback','renew','rotate','logs','cache','compute-enable','compute-disable','compute-token','ota-import','access']);p.add_argument('args',nargs='*');a=p.parse_args()
    STAGE.mkdir(mode=0o700,exist_ok=True)
    with (STAGE/'deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.action=='install':install(*a.args);return
        if not installed():raise RuntimeError('Huawei service not installed')
        if a.action=='import':import_archive(*a.args)
        elif a.action=='access':
            if len(a.args)!=1 or len(a.args[0])>65536:raise ValueError('ACCESS_RPC_SIZE')
            run('runuser','-u',USER,'--','/usr/bin/python3','-B',APP/'current/huawei/access_admin.py',STATE,a.args[0],timeout=50)
        elif a.action=='status':status()
        elif a.action=='profile':profile()
        elif a.action=='publish':change_bind('0.0.0.0')
        elif a.action=='private':change_bind('127.0.0.1')
        elif a.action=='rollback':rollback()
        elif a.action=='renew':
            if certificates(config()['ip']) and active():run('systemctl','restart',UNIT);health()
        elif a.action=='rotate':
            old=(STATE/'read-token.txt').read_bytes()
            try:
                atomic(STATE/'read-token.txt',secrets.token_urlsafe(32).encode(),0o640,pwd.getpwnam(USER).pw_gid);run('systemctl','restart',UNIT);health()
            except Exception:atomic(STATE/'read-token.txt',old,0o640,pwd.getpwnam(USER).pw_gid);run('systemctl','restart',UNIT,check=False);raise
        elif a.action=='cache':prepare_parquet()
        elif a.action=='compute-enable':enable_compute()
        elif a.action=='compute-disable':disable_compute()
        elif a.action=='compute-token':compute_token()
        elif a.action=='ota-import':import_ota(*a.args)
        elif a.action=='logs':run('journalctl','-u',UNIT,'-n','50','--no-pager',timeout=20)
        elif a.action in ('start','stop','restart'):
            if a.action=='stop':
                run('systemctl','stop',UNIT)
                if compute_active():run('systemctl','stop',COMPUTE)
            else:
                if compute_enabled():run('systemctl',a.action,COMPUTE);compute_health()
                run('systemctl',a.action,UNIT);health()
if __name__=='__main__':main()
