"""Explicit, per-user download routing. Never change Windows proxy settings."""
import json,os,tempfile,urllib.request,subprocess
from pathlib import Path
from urllib.parse import urlsplit

LABELS={'auto':'自动','system':'系统代理','direct':'直连','manual':'手动代理'}

def explain_error(code):
    return {5:'代理地址无法解析',6:'下载服务器地址无法解析',7:'无法连接服务器或代理',18:'传输中断，文件尚未完整',28:'连接或传输超时',35:'TLS 握手失败',56:'连接在传输中被中断',60:'TLS 证书校验失败，请检查系统时间或代理证书'}.get(code,'下载未完成')

def settings_path():
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope/download-network.json'

def validate(value):
    if value.get('mode','auto') not in LABELS:raise ValueError('无效连接方式')
    timeout=int(value.get('transfer_timeout',600))
    if not 60<=timeout<=3600:raise ValueError('大文件超时需为 60–3600 秒')
    result={'mode':value.get('mode','auto'),'proxy':value.get('proxy','').strip(),'transfer_timeout':timeout}
    if result['mode']=='manual':
        u=urlsplit(result['proxy'])
        if u.scheme not in ('http','https','socks5','socks5h') or not u.hostname or u.path not in ('','/') or u.query or u.fragment:raise ValueError('代理地址需为 http://主机:端口 或 socks5h://主机:端口')
        if u.username or u.password:raise ValueError('不在配置文件中保存代理密码，请使用系统代理认证。')
        if u.port is not None and not 1<=u.port<=65535:raise ValueError('代理端口无效')
    return result

def load():
    path=settings_path()
    if not path.exists():return {'mode':'auto','proxy':'','transfer_timeout':600}
    try:return validate(json.loads(path.read_text(encoding='utf-8')))
    except (ValueError,TypeError,AttributeError):raise RuntimeError('下载连接配置无效，请打开“下载连接设置”重新保存。')

def save(value):
    value=validate(value);path=settings_path();path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump(value,out)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def registry_proxies():
    fn=getattr(urllib.request,'getproxies_registry',None)
    return fn() if fn else {}

def route(url):
    cfg=load();mode=cfg['mode'];scheme=urlsplit(url).scheme;host=urlsplit(url).netloc
    if mode=='direct':return None,'直连','*'
    if mode=='manual':return cfg['proxy'],'手动代理',''
    env=urllib.request.getproxies_environment() if mode=='auto' else {}
    proxy=env.get(scheme) or env.get('all')
    if proxy:
        return proxy,'环境代理',env.get('no','')
    proxies=registry_proxies();proxy=proxies.get(scheme) or proxies.get('all')
    bypass=getattr(urllib.request,'proxy_bypass_registry',lambda h:False)
    if proxy and not bypass(host):
        return proxy if '://' in proxy else 'http://'+proxy,'系统代理',''
    return None,'直连（未找到适用的静态代理；PAC 可改用手动代理）','*'

def curl_options(url):
    proxy,label,bypass=route(url)
    return ['--proxy',proxy or '', '--noproxy',bypass],label

def fetch_file(url,path,timeout):
    """Keep incomplete bytes for the next attempt. Never execute this file here."""
    from common import external_call
    curl=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/curl.exe'
    options,label=curl_options(url)
    for attempt in range(2):
        offset=path.stat().st_size if path.exists() else 0
        args=[str(curl),'--silent','--show-error','--location','--fail','--proto','=https','--proto-redir','=https',
              '--connect-timeout','10','--max-time',str(timeout),'--max-filesize',str(100*1024**2),'--output',str(path),'--write-out','%{http_code} %{size_download} %{time_total}',*options]
        if offset:args+=['--continue-at',str(offset)]
        result=external_call(subprocess.run,[*args,url],capture_output=True,text=True,timeout=timeout+15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode==0:return
        fields=result.stdout.strip().split();code=fields[0] if fields else '000'
        if offset and attempt==0 and (result.returncode==33 or code=='416'):
            path.unlink(missing_ok=True);continue
        size=path.stat().st_size if path.exists() else 0
        reason='HTTP '+code if code.isdigit() and int(code)>=400 else explain_error(result.returncode)
        raise RuntimeError('UPDATE_NETWORK: '+reason+'；连接方式：'+label+'；curl='+str(result.returncode)+'；已保留 '+str(size)+' 字节断点，再次下载 / 更新将继续；未替换现有软件。')

def device_status():
    # Local USB traffic must never use an Internet proxy or release downloader.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://192.168.10.1/api/device/status',timeout=2) as response:
        return json.loads(response.read(65536))
