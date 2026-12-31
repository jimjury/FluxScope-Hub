"""Read-only desktop identity registry; PID reuse and replaced EXEs are distinct."""
import atexit
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid
import tempfile
import psutil
import releases as R
if not getattr(sys,'frozen',False):sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))

NAMES={'manager':'FluxScope-Manager.exe','pc':'FluxScope-PC.exe','flasher':'FluxScope-ESP32-Flasher.exe'}
CURRENT=None


def registry():
    return Path(os.environ.get('FLUXSCOPE_INSTANCE_DIR',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope/instances')))


def known_image(component):
    try:
        path=registry().parent/'components'/(component+'.json')
        if path.stat().st_size>4096:return None
        value=json.loads(path.read_text(encoding='utf-8'))
        image=value['executable']
        if value.get('component')!=component or not isinstance(image,str) or image.startswith(('\\\\','//')) or not Path(image).is_absolute():return None
        return Path(image)
    except (OSError,ValueError,KeyError,TypeError):return None


def start(component):
    global CURRENT
    path=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve()
    row={'component':component,'version':R.VERSION,'revision':R.COMMIT,'pid':os.getpid(),
         'created':psutil.Process().create_time(),'started':time.time(),'instance':uuid.uuid4().hex,
         'executable':str(path),'image_sha256':R.sha(path),'frozen':bool(getattr(sys,'frozen',False))}
    base=registry();base.mkdir(parents=True,exist_ok=True)
    dest=base/(row['instance']+'.json')
    dest.write_text(json.dumps(row),encoding='utf-8')
    if row['frozen']:
        receipt=base.parent/'components'/(component+'.json');receipt.parent.mkdir(parents=True,exist_ok=True)
        fd,staged=tempfile.mkstemp(dir=receipt.parent,prefix='.component-')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump({'component':component,'executable':str(path)},out)
            os.replace(staged,receipt)
        finally:
            if os.path.exists(staged):os.unlink(staged)
    atexit.register(lambda:dest.unlink(missing_ok=True))
    import diagnostics
    diagnostics.emit(base.parent,row,'startup','GUI_STARTED')
    CURRENT=row
    return row


def running(component,folder=None):
    found=[]
    paths=[]
    for path in registry().glob('*.json'):
        try:paths.append((path.stat().st_mtime_ns,path))
        except OSError:pass
    for _,path in sorted(paths,reverse=True)[:128]:
        try:
            if path.stat().st_size>4096:continue
            row=json.loads(path.read_text(encoding='utf-8'))
            if row.get('component')!=component:continue
            process=psutil.Process(row['pid'])
            if abs(process.create_time()-row['created'])>.01:continue
            if row.get('frozen'):
                if os.path.normcase(process.exe())!=os.path.normcase(row['executable']):continue
                if folder and Path(row['executable']).parent.resolve()!=Path(folder).resolve():continue
            elif component!='manager':continue
            if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',str(row.get('version',''))):found.append(row)
        except (OSError,ValueError,KeyError,TypeError,psutil.Error):continue
    return sorted(found,key=lambda r:r['started'],reverse=True)


def installed(path):
    """Read PE resources without executing an unknown or old application."""
    path=Path(path)
    if str(path).startswith(('\\\\','//')):return 'UNVERIFIED',''
    if not path.is_file():return 'NOT_INSTALLED',''
    if os.name!='nt':return 'UNVERIFIED',''
    dll=ctypes.windll.version
    size=dll.GetFileVersionInfoSizeW(str(path),None)
    if not 0<size<1024*1024:return 'UNVERIFIED',''
    data=ctypes.create_string_buffer(size)
    if not dll.GetFileVersionInfoW(str(path),0,size,data):return 'UNVERIFIED',''
    def query(key):
        pointer=ctypes.c_void_p();length=ctypes.c_uint()
        if dll.VerQueryValueW(data,'\\StringFileInfo\\040904B0\\'+key,ctypes.byref(pointer),ctypes.byref(length)) and length.value:
            return ctypes.wstring_at(pointer,length.value-1)
        return ''
    version=query('ProductVersion');revision=query('PrivateBuild')
    return (version,revision) if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version) and re.fullmatch('[a-f0-9]{40}|development',revision) else ('UNVERIFIED','')
