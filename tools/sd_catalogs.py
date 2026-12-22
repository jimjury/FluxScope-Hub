"""Write bounded, indexed SD manifests; weights/data stay unchanged and private."""
from collections import OrderedDict
from pathlib import Path
import hashlib
import json
import re


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write_catalogs(root, resources, browser_note=''):
    root = Path(root)
    if (root / 'manifest.json').exists() or (root / 'catalogs').exists():
        raise ValueError('Catalog output already exists; use a new folder')
    resources = list(resources)
    if not resources or len({r['id'] for r in resources}) != len(resources):
        raise ValueError('Missing or duplicate resource IDs')
    groups = OrderedDict()
    scalers = {r['id']: r for r in resources if r['kind'] == 'scaler'}
    for r in resources:
        if r['kind'] == 'scaler':
            continue
        group = r.get('metadata', {}).get('collection', '导入模型') if r['kind'] == 'model' else ''
        task = r.get('metadata', {}).get('task_profile', 'soc')
        if not isinstance(task,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',task):
            raise ValueError('Invalid SD task profile')
        groups.setdefault((r['kind'], group, task), []).append(r)
    pages = []
    for (kind, group, task), items in groups.items():
        current = OrderedDict()
        def add_page():
            pages.append((kind, group, task, list(current.values())))
        for r in items:
            extra = [r] + ([scalers[r['scaler_id']]] if r.get('scaler_id') else [])
            candidate = dict(current)
            candidate.update((x['id'], x) for x in extra)
            if current and (len(candidate) > 128 or len(encode({'format': 'fluxscope.sd.v1', 'resources': list(candidate.values())})) > 48 * 1024):
                add_page()
                current.clear()
                candidate = {x['id']: x for x in extra}
            if len(candidate) > 128 or len(encode({'format': 'fluxscope.sd.v1', 'resources': list(candidate.values())})) > 48 * 1024:
                raise ValueError('One resource declaration exceeds manifest limits')
            current.update(candidate)
        if current:
            add_page()
    if len(pages) > 64:
        raise ValueError('Too many catalog pages (maximum 64)')
    index = []
    for number, (kind, group, task, items) in enumerate(pages, 1):
        path = f'catalogs/p{number:03d}/manifest.json'
        raw = encode({'format': 'fluxscope.sd.v1', 'resources': items})
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=False)
        dest.write_bytes(raw)
        index.append({'id': f'p{number:03d}', 'kind': kind, 'group': group, 'task_profile': task, 'path': path,
                      'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    # A bounded legacy fallback is retained, but full browsing requires V1.2.13.
    fallback = []
    for kind in ('dataset', 'model'):
        item = next((r for r in resources if r['kind'] == kind), None)
        if item:
            fallback.append(item)
            if item.get('scaler_id'):
                fallback.append(scalers[item['scaler_id']])
    manifest = {'format': 'fluxscope.sd.v1', 'resources': fallback, 'catalogs': index,
                'browser_note': browser_note}
    raw = encode(manifest)
    if len(raw) > 65536:
        raise ValueError('Catalog index exceeds 64KiB')
    (root / 'manifest.json').write_bytes(raw)
    return index
