"""User-selected download location; bundled engine remains unchanged."""
import json,os,re
from pathlib import Path
import common as C

def settings_path():
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScopeFlasher'/'settings.json'

def load():
    value=C.read_json(settings_path(),{}).get('download_dir','')
    return value if isinstance(value,str) else ''

def save(folder):
    path=Path(folder).resolve()
    if not path.is_dir():raise ValueError('请选择存在的下载目录')
    current=C.read_json(settings_path(),{});current['download_dir']=str(path)
    C.atom(settings_path(),json.dumps(current,ensure_ascii=False).encode('utf-8'));return str(path)

def destination(base,manifest):
    if not base:return None
    version=manifest.get('version','')
    if not re.fullmatch(r'\d+\.\d+\.\d+',version):raise ValueError('固件版本无效，不能确定下载目录')
    path=Path(base)
    if not path.is_dir():raise ValueError('下载目录不存在，请重新选择目录')
    return path/('firmware-'+version)

def engine_directory():
    import importlib.util
    spec=importlib.util.find_spec('esptool')
    if not spec or not spec.origin:raise ValueError('未找到内置烧录引擎，请先检测引擎')
    path=Path(spec.origin).resolve().parent
    if not path.is_dir():raise ValueError('内置引擎目录不可用')
    return path
