"""Bounded local task history and optional progress; never changes transport policy."""
import contextlib,threading,time,json,os,tempfile,re,shutil
from pathlib import Path
_local=threading.local()

class Result:
    def __init__(self,message,path=None):self.message=message;self.path=path

def summary(text):
    text=str(text);head=text.splitlines()[0] if text else ''
    compact=head[:80]+('…' if len(head)>80 else '')
    return compact+('（详情见操作记录）' if '\n' in text or len(head)>80 else '')

@contextlib.contextmanager
def reporting(callback):
    previous=getattr(_local,'callback',None);_local.callback=callback
    try:yield
    finally:_local.callback=previous

def reporter():return (getattr(_local,'callback',None) or (lambda *a,**kw:None))
def stage(text,current=None,total=None):reporter()(text,current,total)

def safe(text):
    text=re.sub(r'https?://[^\s；，。]+','[地址已隐藏]',str(text))
    text=re.sub(r'(?i)(bearer\s+|(?:token|令牌|password|密码)\s*[:=]\s*)[^\s；，。]+',r'\1[已隐藏]',text)
    return text[:3000]

def record(path,item):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    rows=history(path);rows.append({k:safe(v) if isinstance(v,str) else v for k,v in item.items()})
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump(rows[-50:],out,ensure_ascii=False)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def history(path):
    try:
        rows=json.loads(Path(path).read_text(encoding='utf-8'))
        return [r for r in rows[-50:] if isinstance(r,dict)] if isinstance(rows,list) else []
    except (OSError,ValueError):return []

def preflight(folder,required=0):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(folder).free<max(16*1024**2,required):raise RuntimeError('磁盘空间不足，请释放空间后重试')
    fd,name=tempfile.mkstemp(dir=folder,prefix='.write-check-');os.close(fd);os.unlink(name)

class Transfer:
    def __init__(self,total,emit=None):self.total=total;self.emit=emit or reporter();self.start=time.monotonic();self.last=0
    def update(self,current,force=False):
        now=time.monotonic()
        if force or now-self.last>=.3:
            self.last=now;self.emit('正在下载',current,self.total)
