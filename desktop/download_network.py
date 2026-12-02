"""Explicit, per-user download routing. Never change Windows proxy settings."""
import json,os,tempfile,urllib.request
from pathlib import Path
from urllib.parse import urlsplit

LABELS={'auto':'自动','system':'系统代理','direct':'直连','manual':'手动代理'}

def explain_error(code):
    return {5:'代理地址无法解析',6:'下载服务器地址无法解析',7:'无法连接服务器或代理',18:'传输中断，文件尚未完整',28:'连接或传输超时',35:'TLS 握手失败',56:'连接在传输中被中断',60:'TLS 证书校验失败，请检查系统时间或代理证书'}.get(code,'下载未完成')

def settings_path():
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope/download-network.json'

def validate(value):
    if value.get('mode','auto') not in LABELS:raise ValueError('无效连接方式')
    result={'mode':value.get('mode','auto'),'proxy':value.get('proxy','').strip()}
    if result['mode']=='manual':
        u=urlsplit(result['proxy'])
        if u.scheme not in ('http','https','socks5','socks5h') or not u.hostname or u.path not in ('','/') or u.query or u.fragment:raise ValueError('代理地址需为 http://主机:端口 或 socks5h://主机:端口')
        if u.username or u.password:raise ValueError('不在配置文件中保存代理密码，请使用系统代理认证。')
        if u.port is not None and not 1<=u.port<=65535:raise ValueError('代理端口无效')
    return result

def load():
    path=settings_path()
    if not path.exists():return {'mode':'auto','proxy':''}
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

def device_status():
    # Local USB traffic must never use an Internet proxy or release downloader.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://192.168.10.1/api/device/status',timeout=2) as response:
        return json.loads(response.read(65536))
