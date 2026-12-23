import hashlib
import json
import shutil
import os
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.2.2'


def uid():
    return datetime.now().strftime('%Y%m%d_%H%M%S_%f')


def _retry_permission(operation):
    # Windows may briefly deny opens/replaces while another process closes a
    # shared file. Bound the wait; persistent denial and bad JSON remain errors.
    for delay in (.005, .01, .02, .04, .08, .1):
        try:
            return operation()
        except PermissionError:
            time.sleep(delay)
    return operation()


def read_json(path, default=None):
    p = Path(path)
    try:
        text = _retry_permission(lambda: p.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return default
    return json.loads(text)


def write_json(path, value):
    p = Path(path)
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_name('.' + p.name + '.' + uuid.uuid4().hex + '.tmp')
    created = False
    try:
        # Exclusive creation retains normal open()/umask permissions and cannot
        # overwrite another writer's staging file.
        with temp.open('x', encoding='utf-8') as stream:
            created = True
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        _retry_permission(lambda: temp.replace(p))
    finally:
        if created:
            try:
                _retry_permission(lambda: temp.unlink(missing_ok=True))
            except OSError:
                # Cleanup must not replace the original write/replace failure.
                pass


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
        for p in (ROOT / folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                rel = p.relative_to(ROOT)
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(p), str(target))
                manifest[str(rel).replace('\\', '/')] = sha(p)
    shutil.copy2(str(ROOT / 'main.py'), str(dest / 'main.py'))
    manifest['main.py'] = sha(ROOT / 'main.py')
    write_json(dest / 'SHA256.json', manifest)


def catalog():
    return read_json(ROOT / 'config/catalog.json', {'models': [], 'weights': [], 'datasets': []})
