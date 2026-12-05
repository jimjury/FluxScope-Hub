import hashlib
import os
import json
import shutil
from datetime import datetime
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('FLUXSCOPE_DATA_ROOT',str(CODE_ROOT))).resolve()
VERSION = '1.2.1'


def uid():
    return datetime.now().strftime('%Y%m%d_%H%M%S_%f')


def read_json(path, default=None):
    p = Path(path)
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else default


def write_json(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_suffix(p.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temp.replace(p)


def local(relative):
    p = (ROOT / relative).resolve()
    if p != ROOT and ROOT not in p.parents:
        raise ValueError('Path must remain inside FluxScope')
    return p


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def archive(path, reason='replace'):
    p = Path(path)
    if p.exists():
        dest = ROOT / 'Archive' / (uid() + '_' + reason) / p.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(p), str(dest))
        return str(dest.relative_to(ROOT))


def snapshot(dest):
    """Freeze executable code, configuration and docs for every run."""
    dest = Path(dest)
    manifest = {}
    for folder in ['app', 'models', 'web', 'config', 'AGENT']:
        base=ROOT if folder=='config' else CODE_ROOT
        for p in (base / folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                rel = p.relative_to(base)
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(p), str(target))
                manifest[str(rel).replace('\\', '/')] = sha(p)
    shutil.copy2(str(CODE_ROOT / 'main.py'), str(dest / 'main.py'))
    manifest['main.py'] = sha(CODE_ROOT / 'main.py')
    write_json(dest / 'SHA256.json', manifest)


def catalog():
    return read_json(ROOT / 'config/catalog.json', {'models': [], 'weights': [], 'datasets': []})
