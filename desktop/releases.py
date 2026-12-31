"""Public, CI-gated release discovery and integrity-checked update staging."""
import os,sys,re,json,hashlib,urllib.request,urllib.error,tempfile,shutil,time,subprocess
import download_network as NET
import task_feedback as F
from pathlib import Path
try:from build_info import COMMIT,VERSION
except ImportError:
    try:from build_info import COMMIT
    except ImportError:COMMIT='development'
    VERSION='1.2.2'
try:from build_info import CHANNEL
except ImportError:CHANNEL='hub'
def version_label(m=None):
    if m is None:return 'V'+VERSION
    return 'V'+m['version'] if m.get('version') else m['tag']
REPO='jimjury/FluxScope-Hub'
NAMES=('FluxScope-Manager.exe','FluxScope-ESP32-Flasher.exe','FluxScope-Hub-rndis.bin','FluxScope-Hub-ncm.bin')
HUB_NAMES=NAMES
HUAWEI_NAMES=('FluxScope-Huawei-Manager.exe','FluxScope-ESP32-Flasher.exe','FluxScope-Hub-rndis.bin','FluxScope-Hub-ncm.bin','FluxScope-Huawei-Source.zip')
if CHANNEL=='huawei':NAMES=HUAWEI_NAMES
PC_NAME='FluxScope-PC.exe'
PC_MANIFEST='https://github.com/'+REPO+('/releases/download/huawei-stable/pc-manifest.json' if CHANNEL=='huawei' else '/releases/latest/download/pc-manifest.json')
LIMIT=100*1024**2
def display_message(value):
    """Keep user-facing update diagnostics neutral; transport URLs stay unchanged."""
    text=str(value)
    text=re.sub(r'https?://[^\s；，。]*github[^\s；，。]*', '更新服务地址',text,flags=re.I)
    return re.sub(r'github(?:usercontent)?(?:\.com)?','更新服务',text,flags=re.I)
def request(url,timeout=40):
    # System curl honors the VM proxy and uses Windows TLS. Keep bounded
    # connect/transfer timeouts and HTTPS-only redirects; never bypass certificates.
    options,route=NET.curl_options(url)
    curl=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/curl.exe'
    if os.name=='nt' and curl.is_file():
        fd,path=tempfile.mkstemp(prefix='fluxscope-download-');os.close(fd)
        try:
            args=[str(curl),'--silent','--show-error','--location','--fail','--proto','=https','--proto-redir','=https',
                  '--connect-timeout','10','--max-time',str(timeout),'--retry','1','--retry-delay','1','--max-filesize',str(LIMIT),
                  '--header','Cache-Control: no-cache','--output',path,'--write-out','%{http_code} %{size_download} %{time_total}',*options,url]
            from common import external_call
            result=external_call(subprocess.run,args,capture_output=True,text=True,timeout=timeout*2+15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode:
                fields=result.stdout.strip().split();code=fields[0] if fields else '000'
                detail='；连接方式：'+route+'；curl='+str(result.returncode)+'；HTTP='+code
                if len(fields)>1:detail+='；已下载字节='+fields[1]
                if code.isdigit() and int(code)>=400:raise RuntimeError('UPDATE_HTTP_'+code+detail)
                raise RuntimeError('UPDATE_NETWORK: '+NET.explain_error(result.returncode)+detail+'。请使用下载连接设置和连接诊断；原软件未被替换。')
            stream=tempfile.TemporaryFile();
            with open(path,'rb') as downloaded:shutil.copyfileobj(downloaded,stream)
            stream.seek(0);return stream
        finally:
            if os.path.exists(path):os.unlink(path)
    try:
        proxy,_,bypass=NET.route(url)
        proxies={url.split(':',1)[0]:proxy} if proxy and not urllib.request.proxy_bypass_environment(url.split('/')[2],{'no':bypass}) else {}
        opener=urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
        return opener.open(urllib.request.Request(url,headers={'User-Agent':'FluxScope-Updater','Cache-Control':'no-cache','Accept':'application/vnd.github+json' if url.startswith('https://api.github.com/') else '*/*'}),timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code==404:raise RuntimeError('UPDATE_HTTP_404: '+('尚无可用正式发布版本，或更新服务不可访问' if '/releases/latest' in url else '发布文件不存在或尚未同步')+'；'+url) from e
        if e.code in (403,429):raise RuntimeError('UPDATE_HTTP_'+str(e.code)+': 更新服务或网络代理限制访问。请检查网络，或手动下载正式发布文件；'+url) from e
        raise RuntimeError('UPDATE_HTTP_'+str(e.code)+': '+url) from e
    except (urllib.error.URLError,TimeoutError) as e:
        raise RuntimeError('UPDATE_NETWORK: '+str(e)+'；'+url) from e
def get_json(url,limit=1024**2):
    with request(url) as r:data=r.read(limit+1)
    if len(data)>limit:raise ValueError('UPDATE_SIZE: metadata too large')
    return json.loads(data)
def validate_manifest(m,tag):
    if m.get('component') in COMPONENT_FILES:
        component=m['component']
        if set(m.get('files',{}))!=COMPONENT_FILES[component] or tag!=m.get('tag') or not re.fullmatch(re.escape(CHANNEL_PREFIX)+'-'+PREFIX[component]+r'-(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)',tag) or m.get('version')!=tag[len(CHANNEL_PREFIX+'-'+PREFIX[component]+'-'):] or not re.fullmatch(r'[a-f0-9]{40}',m.get('commit','')) or m.get('schema')!=1:raise ValueError('UPDATE_MANIFEST: invalid component identity')
        for x in m['files'].values():
            if type(x.get('size')) is not int or not 0<x['size']<=LIMIT or not re.fullmatch(r'[a-f0-9]{64}',x.get('sha256','')):raise ValueError('UPDATE_MANIFEST: invalid file')
        return m
    if m.get('schema')!=1 or m.get('tag')!=tag or not isinstance(tag,str) or not re.fullmatch(r'(?:hub-[0-9]+-[0-9]+|huawei-[0-9]+-[0-9]+|v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))',tag) or not re.fullmatch(r'[a-f0-9]{40}',m.get('commit','')):raise ValueError('UPDATE_MANIFEST: invalid version')
    if 'version' in m and (not isinstance(m['version'],str) or not re.fullmatch(r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)',m['version'])):raise ValueError('UPDATE_MANIFEST: invalid semantic version')
    if tag.startswith('v') and m.get('version')!=tag[1:]:raise ValueError('UPDATE_MANIFEST: version mismatch')
    if CHANNEL=='huawei' and not tag.startswith('huawei-'):raise ValueError('UPDATE_CHANNEL: expected Huawei release')
    if CHANNEL!='huawei' and tag.startswith('huawei-'):raise ValueError('UPDATE_CHANNEL: expected Hub release')
    files=m.get('files',{})
    if set(files) not in (set(NAMES),{PC_NAME}):raise ValueError('UPDATE_MANIFEST: incomplete release')
    for n,x in files.items():
        if type(x.get('size')) is not int or not 0<x['size']<=LIMIT or not re.fullmatch(r'[a-f0-9]{64}',x.get('sha256','')):raise ValueError('UPDATE_MANIFEST: invalid file')
    return m
# Public release asset URL is documented by GitHub. No anonymous REST API
# query is needed on either desktop tool, including shared-IP networks.
LATEST_MANIFEST='https://github.com/'+REPO+('/releases/download/huawei-stable/manifest.json' if CHANNEL=='huawei' else '/releases/latest/download/manifest.json')
def latest_release():
    m=get_json(LATEST_MANIFEST)
    if not isinstance(m,dict):raise ValueError('UPDATE_MANIFEST: expected JSON object')
    if set(m.get('files',{}))!=set(NAMES):raise ValueError('UPDATE_MANIFEST: incomplete release')
    return validate_manifest(m,m.get('tag',''))
def latest_pc_release():
    m=get_json(PC_MANIFEST)
    if not isinstance(m,dict) or set(m.get('files',{}))!={PC_NAME}:raise ValueError('UPDATE_MANIFEST: PC release unavailable')
    return validate_manifest(m,m.get('tag',''))
# Separate stable indexes; only the migration baseline may use legacy manifests.
CHANNEL_PREFIX='huawei' if CHANNEL=='huawei' else 'hub'
COMPONENT_FILES={'esp32':set(HUB_NAMES[2:]),'manager':{'FluxScope-Huawei-Manager.exe'} if CHANNEL=='huawei' else {HUB_NAMES[0]},'flasher':{HUB_NAMES[1]},'pc':{PC_NAME}}
PREFIX={'esp32':'fw','manager':'manager','flasher':'flasher','pc':'pc'}
if CHANNEL=='huawei':
    COMPONENT_FILES['source']={'FluxScope-Huawei-Source.zip'}
    PREFIX['source']='source'
SOURCE_INDEX='https://raw.githubusercontent.com/'+REPO+'/source-stable/release.txt'

def source_release():
    if CHANNEL=='huawei':return component_release('source')['commit']
    # The tested source channel is independent of every EXE version/commit.
    with request(SOURCE_INDEX+'?check='+str(int(time.time()//60))) as response:
        raw=response.read(129)
    if len(raw)>128:raise ValueError('UPDATE_SOURCE_INDEX: invalid source index')
    try:commit=raw.decode('ascii').strip()
    except UnicodeDecodeError:raise ValueError('UPDATE_SOURCE_INDEX: invalid source index') from None
    if not re.fullmatch(r'[0-9a-f]{40}',commit):raise ValueError('UPDATE_SOURCE_INDEX: invalid source commit')
    return commit

def component_release(component):
    prefix=PREFIX[component]
    branch=('huawei-' if CHANNEL=='huawei' else '')+('esp32-ota-stable' if component=='esp32' else component+'-stable')
    url=f'https://raw.githubusercontent.com/{REPO}/{branch}/'+('firmware-release.txt' if component=='esp32' else 'release.txt')
    try:
        with request(url) as response:tag=response.read(128).decode('ascii').strip()
    except RuntimeError as e:
        if component!='esp32' and 'UPDATE_HTTP_404' in str(e):return latest_pc_release() if component=='pc' else latest_release()
        raise
    if not re.fullmatch(re.escape(CHANNEL_PREFIX)+'-'+prefix+r'-[0-9]+\.[0-9]+\.[0-9]+',tag):raise ValueError('UPDATE_MANIFEST: invalid component index')
    name='firmware-usb-manifest.json' if component=='esp32' else 'component-manifest.json'
    m=get_json(f'https://github.com/{REPO}/releases/download/{tag}/{name}')
    validate_manifest(m,tag)
    if m.get('component')!=component:raise ValueError('UPDATE_MANIFEST: wrong component')
    return m
def update_available(m,local=None):
    def v(x):return tuple(map(int,x.split('.')))
    return v(m['version'])>v(local or VERSION)
def dated(text):
    return time.strftime('%Y-%m-%d %H:%M:%S')+'  '+str(text)
def open_folder(path):
    path=Path(path)
    if not path.is_dir():raise ValueError('目录不存在')
    if os.name=='nt':os.startfile(str(path))
    else:subprocess.Popen(['xdg-open',str(path)])
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as r:
        for b in iter(lambda:r.read(65536),b''):h.update(b)
    return h.hexdigest()
def download(m,name,folder):
    validate_manifest(m,m['tag'])
    if name not in set(NAMES)|{PC_NAME} or name not in m['files']:raise ValueError('Invalid asset')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);dest=folder/name;expected=m['files'][name]
    F.stage('检查下载目录与磁盘空间');F.preflight(folder,expected['size']*2+16*1024**2);meter=F.Transfer(expected['size'])
    if dest.is_file() and dest.stat().st_size==expected['size'] and sha(dest)==expected['sha256']:return dest
    timeout=NET.load()['transfer_timeout']
    curl=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/curl.exe'
    if os.name=='nt' and curl.is_file():
        part=folder/('.'+name+'.part');meta=folder/('.'+name+'.part.json')
        identity={'commit':m['commit'],**expected}
        try:previous=json.loads(meta.read_text(encoding='utf-8'))
        except (OSError,ValueError):previous=None
        if previous!=identity:
            part.unlink(missing_ok=True);meta.write_text(json.dumps(identity),encoding='utf-8')
        if part.exists() and part.stat().st_size>expected['size']:part.unlink()
        if not (part.is_file() and part.stat().st_size==expected['size'] and sha(part)==expected['sha256']):
            import threading
            stop=threading.Event()
            def observe():
                while not stop.wait(.3):
                    try:meter.update(part.stat().st_size)
                    except OSError:pass
            monitor=threading.Thread(target=observe,daemon=True);monitor.start()
            try:NET.fetch_file('https://github.com/'+REPO+'/releases/download/'+m['tag']+'/'+name,part,timeout=timeout)
            finally:stop.set();monitor.join(1)
        meter.update(part.stat().st_size,True);F.stage('校验下载完整性')
        if part.stat().st_size!=expected['size']:raise ValueError('UPDATE_SIZE: incomplete download; partial file retained for retry')
        if sha(part)!=expected['sha256']:
            part.unlink();raise ValueError('UPDATE_HASH: download integrity failed; unsafe partial removed')
        os.replace(part,dest);meta.unlink(missing_ok=True);return dest
    fd,tmp=tempfile.mkstemp(dir=folder,prefix='.download-')
    try:
        h=hashlib.sha256();n=0
        with os.fdopen(fd,'wb') as out,request('https://github.com/'+REPO+'/releases/download/'+m['tag']+'/'+name,timeout=timeout) as r:
            for b in iter(lambda:r.read(65536),b''):
                n+=len(b)
                if n>expected['size']:raise ValueError('UPDATE_SIZE: too many bytes')
                h.update(b);out.write(b);meter.update(n)
        F.stage('校验下载完整性')
        if n!=expected['size'] or h.hexdigest()!=expected['sha256']:raise ValueError('UPDATE_HASH: download integrity failed')
        os.replace(tmp,dest);return dest
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def cache(m):
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope'/'updates'/m['tag']
def child_env():
    env=os.environ.copy();env['PYINSTALLER_RESET_ENVIRONMENT']='1';return env
def start_update(m,name,keep_backup=True):
    if not update_available(m):raise ValueError("UPDATE_VERSION: no newer version")
    if not getattr(sys,'frozen',False) or os.name!='nt':raise RuntimeError('Self-update requires the packaged Windows EXE')
    target=Path(sys.executable).resolve();F.preflight(target.parent,m['files'][name]['size']*3);stage=download(m,name,cache(m));F.stage('验证新程序，准备备份与替换')
    # Prevent overwriting the live process or running an incompatible candidate.
    if stage.resolve()==target:raise RuntimeError('UPDATE_PATH: move the EXE outside its download cache')
    with tempfile.TemporaryDirectory() as d:
        marker=Path(d)/'version.txt'
        p=subprocess.run([str(stage),'--update-probe',str(marker)],env=child_env(),timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if p.returncode or not marker.is_file() or marker.read_text(encoding='ascii')!=m['commit']:raise RuntimeError('UPDATE_PROBE: candidate version check failed')
    subprocess.Popen([str(stage),'--install-update',str(target),m['files'][name]['sha256'],str(os.getpid()),'keep' if keep_backup else 'discard'],env=child_env(),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def install_candidate(stage,target,expected,timeout=90,backup_path=None):
    stage=Path(stage);target=Path(target)
    if not re.fullmatch(r'[a-f0-9]{64}',expected) or sha(stage)!=expected:raise ValueError('UPDATE_HASH: staged executable mismatch')
    if not target.is_file() or target.suffix.lower()!='.exe' or stage.resolve()==target.resolve():raise ValueError('UPDATE_PATH: invalid executable target')
    fd,tmp=tempfile.mkstemp(dir=target.parent,suffix='.exe');os.close(fd)
    backup=Path(backup_path) if backup_path else target.with_name(target.name+'.previous')
    try:
        shutil.copyfile(stage,tmp)
        if sha(tmp)!=expected:raise ValueError('UPDATE_HASH: copied executable mismatch')
        deadline=time.monotonic()+timeout
        while True:
            try:
                # Windows may keep the old one-file bootloader open briefly after exit.
                shutil.copy2(target,backup)
                os.replace(tmp,target);break
            except PermissionError:
                if time.monotonic()>=deadline:raise
                time.sleep(.5)
        return backup
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def validate_ack(receipt,target):
    if receipt!={'commit':COMMIT,'target':str(Path(target).resolve())}:raise RuntimeError('UPDATE_START: 启动回执不一致')

def write_ack(path,target):
    path=Path(path);fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.startup-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump({'commit':COMMIT,'target':str(Path(target).resolve())},out)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def confirm_update(window):
    marker=os.environ.pop('FLUXSCOPE_UPDATE_ACK','');expected=os.environ.pop('FLUXSCOPE_UPDATE_COMMIT','')
    if not marker or expected!=COMMIT:return
    target=Path(sys.executable).resolve();path=Path(marker)
    if path.parent.resolve()!=target.parent or not path.name.startswith('.'+target.name+'.startup-'):return
    def ack():
        write_ack(path,target)
        from tkinter import messagebox
        messagebox.showinfo('更新软件','软件已更新至 '+version_label()+'，新版本启动核验通过。',parent=window)
    window.after_idle(ack)

def special_mode():
    if len(sys.argv)==3 and sys.argv[1]=='--update-probe':
        Path(sys.argv[2]).write_text(COMMIT,encoding='ascii');return True
    if len(sys.argv) in (5,6) and sys.argv[1]=='--install-update':
        target=Path(sys.argv[2]);log=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope'/'update.log'
        log.parent.mkdir(parents=True,exist_ok=True)
        try:
            import psutil
            try:psutil.Process(int(sys.argv[4])).wait(timeout=90)
            except psutil.NoSuchProcess:pass
            keep=len(sys.argv)==5 or sys.argv[5]=='keep'
            backup=install_candidate(Path(sys.executable),target,sys.argv[3],backup_path=None if keep else target.with_name(target.name+'.rollback-'+str(os.getpid())))
            if target.name==PC_NAME:
                # Retain the existing PC updater contract; this release does not replace PC.
                try:subprocess.Popen([str(target)],env=child_env(),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                except Exception:os.replace(backup,target);raise
            else:
                marker=target.with_name('.'+target.name+'.startup-'+str(os.getpid())+'.json')
                env=child_env();env['FLUXSCOPE_UPDATE_ACK']=str(marker);env['FLUXSCOPE_UPDATE_COMMIT']=COMMIT
                child=None
                try:
                    child=subprocess.Popen([str(target)],env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    deadline=time.monotonic()+60
                    while not marker.is_file():
                        if child.poll() is not None or time.monotonic()>deadline:raise RuntimeError('UPDATE_START: 新版本启动未确认，正在恢复备份')
                        time.sleep(.2)
                    receipt=json.loads(marker.read_text(encoding='utf-8'))
                    validate_ack(receipt,target)
                except Exception:
                    if child and child.poll() is None:
                        import psutil
                        parent=psutil.Process(child.pid);children=parent.children(recursive=True)
                        for process in reversed(children):
                            try:process.terminate()
                            except psutil.NoSuchProcess:pass
                        child.terminate();child.wait(timeout=15)
                    os.replace(backup,target);raise
                finally:marker.unlink(missing_ok=True)
            if not keep:backup.unlink(missing_ok=True)
            with log.open('a',encoding='utf-8') as out:out.write(dated('Updated '+target.name+' to '+COMMIT)+'\n')
        except Exception as e:
            with log.open('a',encoding='utf-8') as out:out.write('UPDATE_INSTALL: '+str(e)+'\n')
            if os.name=='nt':
                import ctypes
                ctypes.windll.user32.MessageBoxW(None,'更新失败，旧版本通常仍可使用。查看 '+str(log),'FluxScope Update',0x10)
        return True
    return False
