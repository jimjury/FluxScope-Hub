"""Portable data-only project capsules. Inspection never extracts or executes files."""
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import zipfile

from app.project_store import ProjectError, label, pack

LIMIT = 256 * 1024 ** 2
CHUNK = 8 * 1024 ** 2
SHA = re.compile(r'[a-f0-9]{64}')
NAME = re.compile(r'[A-Za-z0-9_.-]{1,120}')
MODEL_FIELDS = ('id', 'name', 'architecture', 'adapter', 'features', 'outputs', 'output_factor', 'output_name', 'output_unit', 'task_profile', 'feature_units', 'options')
ASSET_META = ('model_id','dataset_id', 'dataset', 'temperature', 'condition', 'kind', 'columns', 'rows', 'target', 'time', 'warmup', 'target_factor', 'sample_interval', 'format', 'column_units', 'experiment_id', 'task_profile', 'features', 'scaler_id')
FORBIDDEN = {'password', 'token', 'compute_token', 'authorization', 'credential', 'secret', 'python', 'executable', 'plugin_path', 'scaler_path', 'weight_path', 'data_path', 'host', 'url', 'endpoint'}


def data_only(value, depth=0, container=None):
    if depth > 30:
        raise ProjectError('PROJECT_DEPTH_LIMIT')
    if isinstance(value, dict):
        signal_map = container in ('mapping', 'feature_units', 'column_units', 'fields', 'tolerances', 'outputs', 'offset', 'scale')
        if any(not isinstance(k, str) or k.lower() in FORBIDDEN and not signal_map for k in value):
            raise ProjectError('PROJECT_PRIVATE_OR_EXECUTABLE_FIELD')
        for k, v in value.items():
            data_only(v, depth + 1, k)
    elif isinstance(value, list):
        for v in value:
            data_only(v, depth + 1, container)
    elif isinstance(value, str) and len(value) > 16384:
        raise ProjectError('PROJECT_TEXT_LIMIT')
    pack(value) if depth == 0 else None


def validate_manifest(value, embedded=True):
    if not isinstance(value, dict) or value.get('format') != 'fluxscope.project.v1':
        raise ProjectError('PROJECT_FORMAT_UNSUPPORTED')
    label(value.get('name'))
    if 'admission_required' in value and type(value['admission_required']) is not bool:
        raise ProjectError('PROJECT_ADMISSION_POLICY')
    data_only(value)
    assets = value.get('assets')
    if not isinstance(assets, list) or len(assets) > 256:
        raise ProjectError('PROJECT_ASSET_LIMIT')
    names, ids, total = set(), set(), 0
    for a in assets:
        if not isinstance(a, dict) or a.get('role') not in ('weight', 'dataset', 'scaler') or not isinstance(a.get('id'), str) or not 0 < len(a['id']) <= 200:
            raise ProjectError('PROJECT_ASSET_INVALID')
        label(a.get('name'), 1024)
        if a['id'] in ids or not SHA.fullmatch(str(a.get('sha256', ''))) or type(a.get('bytes')) is not int or not 0 <= a['bytes'] <= LIMIT:
            raise ProjectError('PROJECT_ASSET_IDENTITY')
        ids.add(a['id'])
        total += a['bytes']
        if embedded:
            chunks = a.get('chunks')
            if not isinstance(chunks, list) or not 1 <= len(chunks) <= 32:
                raise ProjectError('PROJECT_CHUNKS_INVALID')
            size = 0
            for c in chunks:
                if not isinstance(c, dict) or not NAME.fullmatch(str(c.get('entry', ''))) or c['entry'] == 'project.json' or c['entry'] in names or not SHA.fullmatch(str(c.get('sha256', ''))) or type(c.get('bytes')) is not int or not 0 <= c['bytes'] <= CHUNK:
                    raise ProjectError('PROJECT_CHUNKS_INVALID')
                names.add(c['entry'])
                size += c['bytes']
            if size != a['bytes']:
                raise ProjectError('PROJECT_ASSET_SIZE')
    if total > LIMIT or len(names) > 1024:
        raise ProjectError('PROJECT_SIZE_LIMIT')
    models = value.get('models', [])
    if not isinstance(models, list) or len(models) > 100:
        raise ProjectError('PROJECT_MODELS_INVALID')
    model_ids = set()
    for m in models:
        if not isinstance(m, dict) or set(m) - set(MODEL_FIELDS) or not isinstance(m.get('id'), str) or m['id'] in model_ids:
            raise ProjectError('PROJECT_MODEL_INVALID')
        model_ids.add(m['id'])
        features = m.get('features')
        if not isinstance(features, list) or not 1 <= len(features) <= 512 or any(not isinstance(f, str) or not f or len(f) > 128 for f in features) or len(set(features)) != len(features):
            raise ProjectError('PROJECT_MODEL_INPUTS')
    plans = value.get('plans', [])
    if not isinstance(plans, list) or len(plans) > 100:
        raise ProjectError('PROJECT_PLANS_INVALID')
    configurations=value.get('configurations',{})
    if not isinstance(configurations,dict) or set(configurations)-{'label','layout','health','instrument','admission','alias'} or sum(len(v) if isinstance(v,list) else 5001 for v in configurations.values())>5000:
        raise ProjectError('PROJECT_CONFIGURATION_LIMIT')
    from app.project_analysis import validate_document
    for kind,items in configurations.items():
        seen_documents=set()
        for item in items:
            if not isinstance(item,dict) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}',str(item.get('id',''))) or item['id'] in seen_documents:
                raise ProjectError('PROJECT_DOCUMENT_INVALID')
            seen_documents.add(item['id']);validate_document(kind,item.get('document'))
    if embedded:
        for a in assets:
            if a['role'] == 'weight' and a.get('metadata', {}).get('model_id') not in model_ids:
                raise ProjectError('PROJECT_MODEL_DEPENDENCY')
            if a.get('metadata', {}).get('scaler_id') and a['metadata']['scaler_id'] not in ids:
                raise ProjectError('PROJECT_SCALER_DEPENDENCY')
        for p in plans:
            body = p.get('body', p.get('request', {}))
            if not isinstance(body, dict) or any(body.get(k) and body[k] not in allowed for k, allowed in [('model_id', model_ids), ('weight_id', ids), ('dataset_id', ids)]):
                raise ProjectError('PROJECT_PLAN_DEPENDENCY')
    return value


def build(manifest, assets):
    """assets maps immutable source IDs to bytes or already-approved local Paths."""
    value = json.loads(pack(manifest))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for asset_index, a in enumerate(value['assets']):
            source = assets[a['id']]
            stream = source.open('rb') if isinstance(source, Path) else io.BytesIO(source)
            whole, total, chunks = hashlib.sha256(), 0, []
            with stream:
                while True:
                    raw = stream.read(CHUNK)
                    if not raw and chunks:
                        break
                    whole.update(raw)
                    total += len(raw)
                    if total > a['bytes'] or total > LIMIT:
                        raise ProjectError('PROJECT_ASSET_CHANGED')
                    name = 'asset-' + a['sha256'] + '-' + str(asset_index) + '-' + str(len(chunks)) + '.bin'
                    archive.writestr(zipfile.ZipInfo(name,(1980,1,1,0,0,0)), raw)
                    chunks.append({'entry': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
                    if not raw:
                        break
            if total != a['bytes'] or whole.hexdigest() != a['sha256']:
                raise ProjectError('PROJECT_ASSET_CHANGED')
            a['chunks'] = chunks
        validate_manifest(value)
        archive.writestr(zipfile.ZipInfo('project.json',(1980,1,1,0,0,0)), pack(value).encode())
    return out.getvalue()


def inspect(raw):
    if len(raw) > LIMIT + 4 * 1024 ** 2:
        raise ProjectError('PROJECT_SIZE_LIMIT')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if not 1 <= len(infos) <= 1025 or len({i.filename for i in infos}) != len(infos):
                raise ProjectError('PROJECT_ZIP_DUPLICATE_OR_LIMIT')
            for i in infos:
                if not NAME.fullmatch(i.filename) or i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or stat.S_ISLNK(i.external_attr >> 16) or i.file_size > (2 * 1024 ** 2 if i.filename == 'project.json' else CHUNK):
                    raise ProjectError('PROJECT_ZIP_ENTRY_INVALID')
            if sum(i.file_size for i in infos) > LIMIT + 2 * 1024 ** 2:
                raise ProjectError('PROJECT_SIZE_LIMIT')
            value = validate_manifest(json.loads(archive.read('project.json').decode('utf-8-sig')))
            expected = {'project.json'}
            for a in value['assets']:
                digest = hashlib.sha256()
                for c in a['chunks']:
                    expected.add(c['entry'])
                    part = archive.read(c['entry'])
                    if len(part) != c['bytes'] or hashlib.sha256(part).hexdigest() != c['sha256']:
                        raise ProjectError('PROJECT_CHUNK_INTEGRITY')
                    digest.update(part)
                if digest.hexdigest() != a['sha256']:
                    raise ProjectError('PROJECT_ASSET_INTEGRITY')
            if expected != {i.filename for i in infos}:
                raise ProjectError('PROJECT_ZIP_UNDECLARED_ENTRY')
            return value
    except (OSError, zipfile.BadZipFile, KeyError, UnicodeError, ValueError, TypeError) as exc:
        if isinstance(exc, ProjectError):
            raise
        raise ProjectError('PROJECT_PACKAGE_INVALID') from exc


def read_assets(raw, manifest):
    # Call only after inspect; each returned asset retains its original exact bytes.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {a['id']: b''.join(archive.read(c['entry']) for c in a['chunks']) for a in manifest['assets']}
