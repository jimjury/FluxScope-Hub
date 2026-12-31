"""One versioned project API shared by loopback UI, constrained gateway and SDK."""
import hashlib
import base64
import json
from pathlib import Path
import re
import sys
import threading
import urllib.parse

from app import project_analysis as analysis, project_capsule as capsule, workflow
from app.durable_batch import Batches
from app.project_store import Store, ProjectError, pack, identity
from app.record_identity import digest as record_identity


class Response:
    def __init__(self, value, status=200, content_type='application/json; charset=utf-8'):
        self.raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        self.status, self.content_type = status, content_type


class API:
    def __init__(self, backend):
        self.b = backend
        self.root = backend.ROOT.resolve()
        self.store = Store(backend.ROOT / 'private' / 'projects')
        self.scheduler_lock = threading.RLock()
        self.transfer_lock = threading.Lock()
        self.batches = Batches(self.store, self.prepare, self.start_project_run, self.inspect_run, self.control_run)

    def proof_matches(self, proof, weight):
        model=next((m for m in self.b.catalog()['models'] if m['id']==weight['model_id']),None)
        declared={k:model[k] for k in workflow.DECLARATION if k in model} if model else None
        if declared is None or not analysis.same_json(proof.get('model_declaration'),declared):return False
        if proof.get('scaler_sha256'):
            if not weight.get('scaler') or self.b.sha(self.b.local(weight['scaler']))!=proof['scaler_sha256']:return False
        return True

    def admission_gate(self, project, weight, validation_only=False):
        owner = self.store.actor(local=True)
        document = self.store.get(owner, project)
        actual_sha = self.b.sha(self.b.local(weight['path']))
        records, after = [], ''
        while True:
            page = self.store.documents(owner, project, 'admission', after)
            records.extend(v for v in page if v['document']['weight_sha256'] == actual_sha)
            if len(page) < 100:
                break
            after = page[-1]['id']
        if any(v['document']['status'] == 'disabled' for v in records):
            raise ProjectError('PROJECT_MODEL_DISABLED', 409)
        passed = [v for v in records if v['document']['status'] == 'passed' and self.proof_matches(v['document'],weight)]
        if document.get('admission_required') and not passed and not validation_only:
            raise ProjectError('PROJECT_MODEL_NOT_VERIFIED', 409)
        return {'id': passed[-1]['id'], 'revision': passed[-1]['revision'], 'reference_sha256': passed[-1]['document']['reference_sha256']} if passed else None

    def resolve_alias(self, actor, project, alias, weight_id=None):
        selected = self.store.document(actor, project, 'alias', alias)
        value = selected['document']
        approved = self.store.document(actor, project, 'admission', value['admission_id'])
        if approved['document']['status'] != 'passed' or approved['document']['weight_sha256'] != value['weight_sha256']:
            raise ProjectError('PROJECT_ALIAS_NOT_VERIFIED', 409)
        target = next((w for w in self.b.catalog()['weights'] if w['id'] == value['weight_id']), None)
        if not target or self.b.sha(self.b.local(target['path'])) != value['weight_sha256'] or weight_id is not None and target['id'] != weight_id:
            raise ProjectError('PROJECT_ALIAS_CHANGED', 409)
        if not self.proof_matches(approved['document'],target):raise ProjectError('PROJECT_ALIAS_NOT_VERIFIED',409)
        return target, dict(id=alias, name=value['name'], revision=selected['revision'], weight_id=target['id'], weight_sha256=value['weight_sha256'], admission_id=approved['id'], admission_revision=approved['revision'])

    def start_project_run(self, body):
        weight = next((w for w in self.b.catalog()['weights'] if w['id'] == body['weight_id']), None)
        if not weight:
            raise ProjectError('PROJECT_ASSET_MISSING')
        request = dict(body, admission_ref=self.admission_gate(body['batch_ref']['project'], weight, body.get('validation_only',False)))
        return self.b.start_run(request)

    def inspect_run(self, run):
        try:
            return self.b.run_info(run)
        except ValueError:
            return None

    def control_run(self, run, body):
        with self.b.LOCK:
            info = self.b.run_info(run)
            if info['status'] in ('queued', 'loading', 'running', 'paused') and not info['control'].get('stop'):
                self.b.write_json(self.b.ROOT / 'runs' / run / 'control.json', dict(info['control'], stop=True, paused=False))

    def tick(self):
        with self.scheduler_lock, self.b.LOCK:
            if not self.b.maintenance_active():self.batches.tick()

    def prepare(self, actor, project, body):
        c = self.b.catalog()
        allowed = set(workflow.FIELDS) | {'resource_bindings', 'plan_ref', 'python', 'trusted_model', 'scaler_path', 'weight_alias'}
        if set(body) - allowed:
            raise ProjectError('PROJECT_REQUEST_FIELD_UNSUPPORTED')
        shared = actor.get('project') is not None
        if type(body.get('validation_only',False)) is not bool:
            raise ProjectError('PROJECT_VALIDATION_PURPOSE')
        if body.get('validation_only'):
            self.store.authorize(actor,project['id'],'maintain')
        alias = body.pop('weight_alias', None)
        if alias is not None:
            target, frozen_alias = self.resolve_alias(actor, project['id'], alias)
            if body.get('model_id') and body['model_id'] != target['model_id']:
                raise ProjectError('PROJECT_ALIAS_MODEL_CHANGED', 409)
            body.update(model_id=target['model_id'], weight_id=target['id'], weight_alias_ref=frozen_alias)
        if shared:
            if any(k in body for k in ('python', 'scaler_path', 'trusted_model')):
                raise ProjectError('PROJECT_REMOTE_EXECUTION_FIELD', 403)
            mids = {m['id'] for m in project.get('models', [])}
            aids = {a['id']: a for a in project.get('assets', [])}
            if body.get('model_id') not in mids or any(body.get(k) not in aids for k in ('weight_id', 'dataset_id')):
                raise ProjectError('PROJECT_RESOURCE_OUT_OF_SCOPE', 403)
            for group, key in [('weights', 'weight_id'), ('datasets', 'dataset_id')]:
                row = next((r for r in c[group] if r['id'] == body[key]), None)
                if not row or self.b.sha(self.b.local(row['path'])) != aids[body[key]]['sha256']:
                    raise ProjectError('PROJECT_RESOURCE_CHANGED', 409)
            m = next((r for r in c['models'] if r['id'] == body['model_id']), None)
            if not m or m.get('adapter', 'builtin') != 'builtin' or m.get('plugin_path'):
                raise ProjectError('PROJECT_REMOTE_BUILTIN_ONLY', 403)
            weight = next(r for r in c['weights'] if r['id'] == body['weight_id'])
            if weight.get('imported') and not weight['path'].lower().endswith('.flux.json'):
                raise ProjectError('PROJECT_IMPORTED_NATIVE_LOCAL_ONLY', 403)
            body.update(python=sys.executable, trusted_model=True, threads=1, device='cpu')
            if body.get('input_kind') == 'raw':
                w = next(r for r in c['weights'] if r['id'] == body['weight_id'])
                if not w.get('scaler') or not any(a['role'] == 'scaler' and a['sha256'] == self.b.sha(self.b.local(w['scaler'])) for a in aids.values()):
                    raise ProjectError('PROJECT_SCALER_NOT_SHARED')
                body['scaler_path'] = w['scaler']
        if body.get('input_kind')=='raw' and not body.get('scaler_path'):
            weight=next((w for w in c['weights'] if w['id']==body.get('weight_id')),None)
            if weight and weight.get('scaler'): body['scaler_path']=weight['scaler']
        checked = workflow.check(c, body, self.b.local, self.b.sha)
        weight = next(w for w in c['weights'] if w['id'] == body['weight_id'])
        body['admission_ref'] = self.admission_gate(project['id'], weight, body.get('validation_only',False))
        # Freeze original registered identities before any scheduler may submit this item.
        body['resource_bindings'] = checked['resources']
        return body

    def record(self, actor, project, run):
        self.store.authorize(actor, project)
        if actor.get('project') is not None and not self.batches.owns_run(actor, project, run):
            raise ProjectError('PROJECT_RUN_OUT_OF_SCOPE', 403)
        source = self.b.run_info(run)
        if source['status'] not in ('completed', 'stopped', 'failed', 'interrupted'):
            raise ProjectError('PROJECT_RUN_NOT_TERMINAL', 409)
        model = source['request'].get('model')
        if not model:
            raise ProjectError('PROJECT_RUN_MODEL_MISSING')
        record = {'id': run, 'status': source['status'], 'request': {k: v for k, v in source['request'].items() if k in workflow.FIELDS},
                  'runtime': {k: v for k, v in source['runtime'].items() if k in ('status', 'source', 'features', 'outputs', 'processed', 'total', 'device', 'precision', 'framework')}, 'summary': source['summary'], 'points': []}
        record['request']['model'] = {k: v for k, v in model.items() if k in ('id', 'name', *workflow.DECLARATION)}
        if source['request'].get('imported_result'):
            record['request']['imported_result'] = True
        if source.get('experiment_context'):
            record['experiment_context']=source['experiment_context']
        path = self.b.ROOT / 'runs' / run / 'events.jsonl'
        size = 0
        if path.is_file():
            with path.open('rb') as stream:
                for line in stream:
                    size += len(line)
                    if size > 128 * 1024 ** 2 or len(record['points']) >= 1000000:
                        raise ProjectError('PROJECT_RECORD_LIMIT')
                    if not line.endswith(b'\n'):
                        break
                    record['points'].append(json.loads(line))
        if source.get('manifest'):
            # Existing manifests carry resource identities and logical execution parameters.
            m = source['manifest']
            record['manifest'] = {k: v for k, v in m.items() if k in ('format', 'run_id', 'submission_id', 'created_at', 'plan', 'project', 'batch', 'integrity', 'alias', 'validation', 'purpose')}
            record['manifest']['resources'] = [{k: v for k, v in r.items() if k in ('role', 'id', 'name', 'sha256', 'declaration', 'metadata')} for r in m.get('resources', [])]
        return record

    def capsule_manifest(self, actor, project, expected_revision=None):
        document = self.store.get(actor, project)
        if expected_revision is not None and expected_revision!=document['revision']:raise ProjectError('PROJECT_REVISION_CONFLICT',409)
        c = self.b.catalog()
        value = {'format': 'fluxscope.project.v1', 'name': document['name'], 'source_revision':document['revision'], 'admission_required':document.get('admission_required',False), 'models': [], 'assets': [], 'plans': document.get('plans', [])}
        assets, model_ids = {}, set()
        for a in document.get('assets', []):
            role = a['role']
            if role == 'scaler':
                # A scaler is exported only through the registered weight dependency.
                row = next((w for w in c['weights'] if w.get('scaler') and self.b.sha(self.b.local(w['scaler'])) == a['sha256']), None)
                if not row:
                    raise ProjectError('PROJECT_SCALER_DEPENDENCY')
                path = self.b.local(row['scaler'])
                metadata = {}
            else:
                row = next((r for r in c['weights' if role == 'weight' else 'datasets'] if r['id'] == a['id']), None)
                if not row:
                    raise ProjectError('PROJECT_ASSET_MISSING')
                path = self.b.local(row['path'])
                metadata = {k: row[k] for k in capsule.ASSET_META if k in row}
                if role == 'weight':
                    model_ids.add(row['model_id'])
                    if row.get('scaler'):
                        original = next((s for s in document['assets'] if s['role'] == 'scaler' and s['sha256'] == self.b.sha(self.b.local(row['scaler']))), None)
                        if original is None:
                            raise ProjectError('PROJECT_SCALER_DEPENDENCY')
                        metadata['scaler_id'] = original['id']
            if path.is_symlink() or self.b.ROOT.resolve() not in path.resolve().parents or self.b.sha(path) != a['sha256']:
                raise ProjectError('PROJECT_ASSET_CHANGED')
            extension = '.flux.json' if path.name.lower().endswith('.flux.json') else path.suffix.lower()
            value['assets'].append(dict(a, name=a['name'], bytes=path.stat().st_size, metadata=metadata, extension=extension))
            assets[a['id']] = path
        for mid in model_ids:
            model = next((m for m in c['models'] if m['id'] == mid), None)
            if model is None or model.get('plugin_path') or model.get('adapter', 'builtin') != 'builtin':
                raise ProjectError('PROJECT_ADAPTER_NOT_PORTABLE')
            declared = {k: v for k, v in model.items() if k in capsule.MODEL_FIELDS}
            original = next((m for m in document.get('models', []) if m['id'] == mid), None)
            if original is not None and not analysis.same_json(original,declared):
                raise ProjectError('PROJECT_MODEL_DECLARATION_CHANGED', 409)
            value['models'].append(declared)
        value['configurations']={}
        for kind in ('label','layout','health','instrument','admission','alias'):
            after='';items=[]
            while True:
                page=self.store.documents(actor,project,kind,after);items.extend(page)
                if len(page)<100:break
                after=page[-1]['id']
            if items:value['configurations'][kind]=items
        capsule.validate_manifest(value, embedded=False)
        return value, assets

    def selection(self, actor, body):
        if actor.get('id') != 'local-owner':
            raise ProjectError('PROJECT_RESOURCE_CONFIGURATION_LOCAL_ONLY', 403)
        catalog = self.b.catalog()
        checked = workflow.check(catalog, body, self.b.local, self.b.sha)
        model = next(m for m in catalog['models'] if m['id'] == body['model_id'])
        weight = next(w for w in catalog['weights'] if w['id'] == body['weight_id'])
        if model.get('plugin_path') or model.get('adapter', 'builtin') != 'builtin':
            raise ProjectError('PROJECT_ADAPTER_NOT_PORTABLE')
        assets = []
        for role, group in [('weight', 'weights'), ('dataset', 'datasets')]:
            row = next(r for r in catalog[group] if r['id'] == body[role + '_id'])
            path = self.b.local(row['path'])
            metadata = {k: row[k] for k in capsule.ASSET_META if k in row}
            assets.append({'role': role, 'id': row['id'], 'name': row['name'], 'sha256': self.b.sha(path), 'bytes': path.stat().st_size, 'metadata': metadata,
                           'extension': '.flux.json' if path.name.lower().endswith('.flux.json') else path.suffix.lower()})
        if weight.get('scaler'):
            path = self.b.local(weight['scaler']); digest = self.b.sha(path); sid = 'scaler-' + digest
            assets.append({'role': 'scaler', 'id': sid, 'name': path.name, 'sha256': digest, 'bytes': path.stat().st_size, 'extension': '.json', 'metadata': {}})
            assets[0]['metadata']['scaler_id'] = sid
        return {'model': {k: v for k, v in model.items() if k in capsule.MODEL_FIELDS}, 'assets': assets, 'bindings': checked['resources']}

    def coverage_records(self, actor, project, runs=None):
        if runs is None:
            with self.store.db() as db:
                runs = [r[0] for r in db.execute('SELECT DISTINCT i.run FROM items i JOIN batches b ON b.id=i.batch WHERE b.project=? AND i.run IS NOT NULL ORDER BY b.created,i.ordinal LIMIT 1000', (project,))]
        if not isinstance(runs, list) or len(runs) > 1000:
            raise ProjectError('PROJECT_COVERAGE_LIMIT')
        records = []
        for rid in runs:
            if actor.get('project') is not None and not self.batches.owns_run(actor, project, rid):
                raise ProjectError('PROJECT_RUN_OUT_OF_SCOPE', 403)
            info = self.b.run_info(rid);request = info['request'];model = request.get('model') or {}
            resource = next((r for r in (info.get('manifest') or {}).get('resources', []) if r.get('role') == 'dataset'), {})
            meta = resource.get('metadata', {})
            outputs = model.get('outputs') or [{'id': 'prediction', 'unit': model.get('output_unit', ''), 'factor': model.get('output_factor', 1)}]
            comparison = analysis.digest([resource.get('sha256'), {k: model[k] for k in workflow.DECLARATION if k in model}, request.get('targets'), request.get('target_column'), request.get('target_factor'), request.get('group_selection'), request.get('input_kind'), {k:request.get(k) for k in ('mapping','warmup','max_points','time_column','axis_column','sample_interval','format')}, next((r.get('sha256') for r in (info.get('manifest') or {}).get('resources',[]) if r.get('role')=='scaler'),None)])
            for index, output in enumerate(outputs):
                summary = info.get('summary') or {};metrics = summary.get('target_metrics', {}).get(output['id'], summary if index == 0 else {})
                records.append({'run_id': rid, 'model_id': request.get('model_id', model.get('id', '')), 'weight_id': request.get('weight_id', ''), 'dataset_id': request.get('dataset_id', ''),
                                'domain': meta.get('dataset', ''), 'temperature': meta.get('temperature', ''), 'condition': meta.get('condition', ''), 'output_id': output['id'], 'unit': output.get('unit', ''),
                                'status': 'imported' if request.get('imported_result') else info['status'], 'RMSE': metrics.get('RMSE'), 'scored': metrics.get('scored', 0), 'comparison_identity': comparison})
        return records

    def transfer_path(self,project,digest,kind='capsules'):
        identity(project,'PRJ_');analysis.sha(digest)
        if kind not in ('capsules','records'):raise ProjectError('PROJECT_TRANSFER_INTEGRITY')
        path=self.root/'packages/project-transfers'/kind/project/(digest+'.bin')
        if any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (path,*path.parents) if p!=self.root and self.root in p.parents):
            raise ProjectError('PROJECT_TRANSFER_INTEGRITY',409)
        self.b.local(path.relative_to(self.root).as_posix())
        return path

    def cache_transfer(self,actor,project,raw,kind):
        import os,tempfile
        self.store.authorize(actor,project,'maintain' if kind=='capsules' else 'view')
        digest=hashlib.sha256(raw).hexdigest()
        if len(raw)>260*1024**2:raise ProjectError('PROJECT_TRANSFER_SIZE_LIMIT',413)
        folder=self.b.local('packages/project-transfers');folder.mkdir(parents=True,exist_ok=True)
        # Only framework-owned, expired transfer copies are candidates for cleanup.
        now=self.store.clock()
        with self.store.db(True) as db:
            expired=db.execute("SELECT project,kind,id,document FROM documents WHERE kind IN ('export-cache-capsules','export-cache-records')").fetchall()
            for row in expired:
                value=json.loads(row['document'])
                if value['expires_at']>=now or row['id']==digest:continue
                identity(row['project'],'PRJ_');analysis.sha(row['id'])
                path=self.transfer_path(row['project'],row['id'],value['kind'])
                path.unlink(missing_ok=True)
                db.execute("DELETE FROM documents WHERE project=? AND kind=? AND id=?",(row['project'],row['kind'],row['id']))
        size=sum(p.stat().st_size for p in folder.glob('*/*/*.bin') if p.is_file() and not p.is_symlink())
        target=self.transfer_path(project,digest,kind)
        if not target.exists() and size+len(raw)>768*1024**2:
            raise ProjectError('PROJECT_TRANSFER_CACHE_FULL',507)
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            if target.stat().st_size!=len(raw) or self.b.sha(target)!=digest:
                raise ProjectError('PROJECT_TRANSFER_INTEGRITY',409)
        else:
            fd,temporary=tempfile.mkstemp(dir=target.parent,prefix='.transfer-')
            try:
                with os.fdopen(fd,'wb') as stream:
                    stream.write(raw);stream.flush();os.fsync(stream.fileno())
                os.replace(temporary,target)
            finally:Path(temporary).unlink(missing_ok=True)
        result={'format':'fluxscope.project-transfer.v1','kind':kind,'id':digest,'sha256':digest,'bytes':len(raw),'chunk_bytes':49152,'expires_at':now+7200}
        with self.store.db(True) as db:
            self.store.authorize(actor,project,'maintain' if kind=='capsules' else 'view',db)
            db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)",(project,'export-cache-'+kind,digest,1,pack(result)))
        return result

    def prepare_capsule(self,actor,project,expected_revision=None):
        self.store.authorize(actor,project,'maintain')
        if not self.transfer_lock.acquire(False):raise ProjectError('PROJECT_TRANSFER_BUSY',429)
        try:
            manifest,assets=self.capsule_manifest(actor,project,expected_revision)
            return self.cache_transfer(actor,project,capsule.build(manifest,assets),'capsules')
        finally:self.transfer_lock.release()

    def prepare_record(self,actor,project,run):
        if not self.transfer_lock.acquire(False):raise ProjectError('PROJECT_TRANSFER_BUSY',429)
        try:return self.cache_transfer(actor,project,analysis.canonical(self.record(actor,project,run)).encode(),'records')
        finally:self.transfer_lock.release()

    def capsule_chunk(self,actor,project,digest,offset,kind='capsules'):
        self.store.authorize(actor,project,'maintain' if kind=='capsules' else 'view');analysis.sha(digest)
        transfer=self.store.document(actor,project,'export-cache-'+kind,digest)['document']
        if transfer['expires_at']<self.store.clock():raise ProjectError('PROJECT_TRANSFER_EXPIRED',410)
        if type(offset) is not int or not 0<=offset<transfer['bytes']:
            raise ProjectError('PROJECT_CURSOR_INVALID')
        path=self.transfer_path(project,digest,kind)
        if not path.is_file() or path.stat().st_size!=transfer['bytes']:raise ProjectError('PROJECT_TRANSFER_INTEGRITY',409)
        with path.open('rb') as stream:stream.seek(offset);part=stream.read(min(transfer['chunk_bytes'],transfer['bytes']-offset))
        if not part:raise ProjectError('PROJECT_TRANSFER_INTEGRITY',409)
        return {'id':digest,'offset':offset,'next':offset+len(part),'total':transfer['bytes'],'chunk':base64.b64encode(part).decode('ascii'),'sha256':hashlib.sha256(part).hexdigest()}

    def restore(self, actor, raw, expected):
        if actor.get('id') != 'local-owner':
            raise ProjectError('PROJECT_RESTORE_LOCAL_ONLY', 403)
        actual = hashlib.sha256(raw).hexdigest()
        if expected != actual:
            raise ProjectError('PROJECT_IMPORT_PREVIEW_CHANGED', 409)
        value = capsule.inspect(raw)
        import_id = 'PRJ_' + actual[:32]
        with self.store.db() as db:
            previous = db.execute('SELECT document FROM projects WHERE id=?', (import_id,)).fetchone()
        if previous:
            if json.loads(previous['document']).get('import_sha256') != actual:
                raise ProjectError('PROJECT_IMPORT_ID_CONFLICT', 409)
            return self.store.get(actor, import_id)
        # Dedicated content-addressed files make an interrupted import safe to inspect/retry.
        root = self.b.ROOT / 'library' / 'project_imports' / actual
        root.mkdir(parents=True, exist_ok=True)
        if not root.resolve().is_relative_to((self.b.ROOT / 'library').resolve()) or root.is_symlink():
            raise ProjectError('PROJECT_IMPORT_PATH')
        data = capsule.read_assets(raw, value)
        mappings = {a['id']: 'project/' + actual[:16] + '/' + str(i) for i, a in enumerate(value['assets'])}
        model_map = {m['id']: 'project/' + actual[:16] + '/model/' + str(i) for i, m in enumerate(value.get('models', []))}
        paths = {}
        for i, a in enumerate(value['assets']):
            extension = a.get('extension') or ('.flux.json' if a['name'].lower().endswith('.flux.json') else Path(a['name']).suffix.lower())
            if a['role'] == 'weight' and extension == '.json' and len(data[a['id']]) <= 32 * 1024 ** 2:
                try:
                    if json.loads(data[a['id']]).get('format') in ('fluxscope.gru.fp32.v1', 'fluxscope.sohuda.fp32.v1'):
                        extension = '.flux.json'
                except (ValueError, TypeError, AttributeError):
                    pass
            if extension != '.flux.json' and not re.fullmatch(r'\.[a-z0-9]{1,12}', extension):
                extension = '.bin'
            path = root / (str(i) + '-' + a['sha256'] + extension)
            if path.is_symlink() or path.exists() and self.b.sha(path) != a['sha256']:
                raise ProjectError('PROJECT_IMPORT_FILE_CONFLICT')
            if not path.exists():
                import os, tempfile
                fd, staged = tempfile.mkstemp(dir=root, prefix='.import-')
                try:
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(data[a['id']])
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(staged, path)
                finally:
                    Path(staged).unlink(missing_ok=True)
            paths[a['id']] = path.relative_to(self.b.ROOT).as_posix()
        with self.b.LOCK:
            catalog = self.b.catalog()
            for m in value.get('models', []):
                new = dict(m, id=model_map[m['id']], imported=True)
                if not any(row['id'] == new['id'] for row in catalog['models']):
                    catalog['models'].append(new)
            for a in value['assets']:
                if a['role'] == 'scaler':
                    continue
                row = dict(a.get('metadata', {}), id=mappings[a['id']], name=a['name'], path=paths[a['id']], sha256=a['sha256'], imported=True)
                if row.get('dataset_id'):row['dataset_id']=mappings.get(row['dataset_id'],row['dataset_id'])
                if a['role'] == 'weight':
                    row['model_id'] = model_map[row['model_id']]
                    if row.get('scaler_id'):
                        row['scaler'] = paths[row.pop('scaler_id')]
                group = 'weights' if a['role'] == 'weight' else 'datasets'
                if not any(old['id'] == row['id'] for old in catalog[group]):
                    catalog[group].append(row)
            self.b.archive(self.b.ROOT / 'config/catalog.json', 'project_import')
            self.b.write_json(self.b.ROOT / 'config/catalog.json', catalog)
        # If the process dies between catalog and SQL commit, retry uses the same
        # immutable files/IDs; original assets and existing project edits survive.
        models = [dict(m, id=model_map[m['id']]) for m in value.get('models', [])]
        assets = []
        for a in value['assets']:
            meta = dict(a.get('metadata', {}))
            if meta.get('dataset_id'):meta['dataset_id']=mappings.get(meta['dataset_id'],meta['dataset_id'])
            if meta.get('model_id'):
                meta['model_id'] = model_map[meta['model_id']]
            if meta.get('scaler_id'):
                meta['scaler_id'] = mappings[meta['scaler_id']]
            assets.append(dict(a, id=mappings[a['id']], metadata=meta))
        plans = json.loads(pack(value.get('plans', [])))
        for plan in plans:
            body = plan.get('body', plan.get('request', {}))
            for key in ('weight_id', 'dataset_id'):
                if body.get(key):
                    body[key] = mappings[body[key]]
            if body.get('model_id'):
                body['model_id'] = model_map[body['model_id']]
            for key in ('weights', 'datasets'):
                if key in plan:
                    plan[key] = [mappings[value] for value in plan[key]]
            for key in ('resources', 'bindings'):
                if key in plan:
                    plan[key] = [dict(r, id=model_map.get(r['id'], mappings.get(r['id'], r['id']))) for r in plan[key]]
        doc = dict(value, models=models, assets=assets, plans=plans, import_sha256=actual)
        with self.store.db(True) as db:
            if not db.execute('SELECT 1 FROM projects WHERE id=?', (import_id,)).fetchone():
                db.execute('INSERT INTO projects VALUES(?,?,?,?,?)', (import_id, doc['name'], 1, pack(doc), self.store.clock()))
                for kind,items in value.get('configurations',{}).items():
                    for item in items:
                        configured=dict(item['document'])
                        if kind=='admission':configured.update(status='pending',imported_validation=True)
                        if kind=='alias':configured['weight_id']=mappings.get(configured['weight_id'],configured['weight_id'])
                        db.execute('INSERT INTO documents VALUES(?,?,?,?,?)',(import_id,kind,item['id'],1,pack(configured)))
                self.store.event(db, import_id, actor, 'project.restore', import_id)
        return self.store.get(actor, import_id)

    def dispatch(self, method, path, query, body=None, credential=None, local=False, binary=None, preview_sha=None):
        actor = self.store.actor(credential, local=local and credential is None)
        q = urllib.parse.parse_qs(query)
        body = body or {}
        if path == '/api/projects':
            if method == 'GET':
                return Response({'api': 'fluxscope.projects.v1', 'projects': self.store.projects(actor), 'role': actor['role']})
            return Response(self.store.create(actor, body.get('name')), 201)
        if path in ('/api/projects/capsule/preview', '/api/projects/capsule/restore') and method == 'POST':
            if actor.get('id') != 'local-owner':
                raise ProjectError('PROJECT_RESTORE_LOCAL_ONLY', 403)
            if binary is None:
                raise ProjectError('PROJECT_PACKAGE_REQUIRED')
            if path.endswith('/restore'):
                return Response(self.restore(actor, binary, preview_sha), 201)
            manifest = capsule.inspect(binary)
            return Response({'sha256': hashlib.sha256(binary).hexdigest(), 'manifest': manifest, 'bytes': sum(a['bytes'] for a in manifest['assets'])})
        match = re.fullmatch(r'/api/projects/(PRJ_[a-f0-9]{32})(?:/(.*))?', path)
        if not match:
            raise ProjectError('PROJECT_ROUTE_NOT_FOUND', 404)
        project, action = match.groups()
        self.store.authorize(actor, project)
        if action == 'selection' and method == 'POST':
            return Response(self.selection(actor, body))
        if not action:
            return Response(self.store.get(actor, project) if method == 'GET' else self.store.update(actor, project, body.get('revision'), body.get('document')))
        if action == 'members':
            return Response(self.store.members(actor, project) if method == 'GET' else self.store.grant(actor, project, body.get('name'), body.get('role')))
        if action == 'revoke' and method == 'POST':
            return Response(self.store.revoke(actor, project, body.get('id')))
        if action == 'lease':
            return Response(self.store.lease(actor, project, body.get('resource', q.get('resource', ['batch'])[0]), body.get('action', 'observe'), body.get('nonce'), body.get('seconds', 120)))
        if action == 'audit' and method == 'GET':
            return Response(self.store.audit(actor, project, int(q.get('after', ['0'])[0])))
        if action == 'batches':
            with self.scheduler_lock, self.b.LOCK:
                if method!='GET':self.b.maintenance_clear()
                return Response(self.batches.list(actor, project, int(q.get('after', ['0'])[0])) if method == 'GET' else self.batches.submit(actor, project, body))
        submission = re.fullmatch(r'batches/submission/([a-f0-9]{32})', action)
        if submission and method == 'GET':
            with self.store.db() as db:
                row = db.execute('SELECT id FROM batches WHERE project=? AND submit=?', (project, submission[1])).fetchone()
            return Response({'found': bool(row), 'batch': self.batches.get(actor, project, row['id']) if row else None})
        batch = re.fullmatch(r'batches/(BATCH_[a-f0-9]{32})(?:/control)?', action)
        if batch:
            with self.scheduler_lock, self.b.LOCK:
                if method!='GET' and body.get('action') in ('resume','recover'):self.b.maintenance_clear()
                return Response(self.batches.get(actor, project, batch[1]) if method == 'GET' else self.batches.change(actor, project, batch[1], body.get('action'),body.get('lease'),require_control=True))
        detail = re.fullmatch(r'admission/([A-Za-z0-9_.:-]{1,128})', action)
        if detail and method == 'GET':
            return Response(self.store.document(actor, project, 'admission', detail[1]))
        if action in ('label', 'instrument', 'layout', 'health', 'admission', 'alias'):
            if method == 'GET':
                rows = self.store.documents(actor, project, action, q.get('after', [''])[0])
                if action == 'admission':
                    rows = [dict(v, document={**{k:x for k,x in v['document'].items() if k != 'checks'}, 'checks_count':len(v['document'].get('checks',[]))}) for v in rows]
                return Response(rows)
            document = body.get('document')
            if action == 'label':
                record = self.record(actor, project, body.get('run_id'))
                analysis.validate_document('label',document)
                outputs=(record['request']['model'].get('outputs') or [{'id':'prediction'}])
                if document['output_id'] not in {v['id'] for v in outputs} or document.get('group','') not in {str(p.get('group','')) for p in record['points']}:
                    raise ProjectError('PROJECT_LABEL_SCOPE')
                if document.get('record_sha256') != record_identity(record):
                    raise ProjectError('PROJECT_LABEL_SOURCE_CHANGED', 409)
            if action == 'instrument' and actor.get('project'):
                raise ProjectError('PROJECT_INSTRUMENT_CONFIGURATION_LOCAL_ONLY', 403)
            return Response(self.store.put_document(actor, project, action, body.get('id'), body.get('revision'), document))
        if action == 'record' and method == 'GET':
            record = self.record(actor, project, q.get('id', [''])[0])
            raw = analysis.canonical(record)
            return Response({'format': 'fluxscope.record-packet.v1', 'record_json': raw, 'sha256': hashlib.sha256(raw.encode()).hexdigest(),'content_format':'fluxscope.record-content.v1','content_sha256':record_identity(record)})
        if action == 'events' and method == 'GET':
            run = q.get('id', [''])[0]
            if actor.get('project') is not None and not self.batches.owns_run(actor, project, run):
                raise ProjectError('PROJECT_RUN_OUT_OF_SCOPE', 403)
            info = self.b.run_info(run)
            offset = int(q.get('offset', ['0'])[0])
            path = self.b.ROOT / 'runs' / run / 'events.jsonl'
            if offset < 0 or path.exists() and offset > path.stat().st_size:
                raise ProjectError('PROJECT_CURSOR_INVALID')
            points = []
            if path.exists():
                with path.open('rb') as stream:
                    if offset:
                        stream.seek(offset - 1)
                        if stream.read(1) != b'\n':
                            raise ProjectError('PROJECT_CURSOR_INVALID')
                    stream.seek(offset)
                    for _ in range(512):
                        line = stream.readline(131073)
                        if not line or not line.endswith(b'\n'):
                            break
                        points.append(json.loads(line))
                        offset = stream.tell()
            return Response({'run_id': run, 'points': points, 'offset': offset, 'status': info['status'], 'more': path.exists() and offset < path.stat().st_size})
        if action == 'record-prepare' and method == 'POST':
            return Response(self.prepare_record(actor,project,body.get('run_id')))
        if action == 'record-chunk' and method == 'GET':
            return Response(self.capsule_chunk(actor,project,q.get('id',[''])[0],int(q.get('offset',['0'])[0]),'records'))
        if action == 'reference-template' and method == 'GET':
            return Response(analysis.reference_template(self.record(actor,project,q.get('id',[''])[0])))
        if action == 'verify' and method == 'POST':
            self.store.authorize(actor, project, 'maintain')
            record = self.record(actor, project, body.get('run_id'))
            if record['request'].get('imported_result'):
                raise ProjectError('PROJECT_REFERENCE_EXECUTION_REQUIRED', 409)
            checked = analysis.reference_check(record, body.get('reference'))
            return Response(self.store.put_document(actor, project, 'admission', body.get('id'), body.get('revision'), checked, verified=True))
        if action == 'recommend' and method == 'POST':
            self.store.authorize(actor, project, 'maintain')
            selected = self.store.document(actor, project, 'admission', body.get('admission_id'))
            weight = next((w for w in self.b.catalog()['weights'] if w['id'] == body.get('weight_id')), None)
            if weight and not any(a['id'] == weight['id'] and a['role'] == 'weight' for a in self.store.get(actor, project)['assets']):
                raise ProjectError('PROJECT_RESOURCE_OUT_OF_SCOPE', 403)
            if not selected or selected['document']['status'] != 'passed' or not weight or self.b.sha(self.b.local(weight['path'])) != selected['document']['weight_sha256']:
                raise ProjectError('PROJECT_RECOMMENDATION_NOT_VERIFIED')
            if not self.proof_matches(selected['document'],weight):raise ProjectError('PROJECT_RECOMMENDATION_NOT_VERIFIED',409)
            value = {'name': body.get('name'), 'admission_id': selected['id'], 'weight_id': weight['id'], 'weight_sha256': selected['document']['weight_sha256']}
            return Response(self.store.put_document(actor, project, 'alias', body.get('id'), body.get('revision'), value, verified=True))
        if action == 'admission-control' and method == 'POST':
            self.store.authorize(actor, project, 'maintain')
            previous = self.store.document(actor, project, 'admission', body.get('id'))
            if body.get('action') not in ('disable', 'reset'):
                raise ProjectError('PROJECT_ADMISSION_ACTION')
            value = dict(previous['document'], status='disabled' if body['action'] == 'disable' else 'pending')
            return Response(self.store.put_document(actor, project, 'admission', body.get('id'), body.get('revision'), value, verified=True))
        if action == 'capsule' and method == 'GET':
            self.store.authorize(actor, project, 'maintain')
            manifest, assets = self.capsule_manifest(actor, project)
            return Response(capsule.build(manifest, assets), content_type='application/zip')
        if action == 'capsule-prepare' and method == 'POST':
            return Response(self.prepare_capsule(actor,project,body.get('revision')))
        if action == 'capsule-chunk' and method == 'GET':
            return Response(self.capsule_chunk(actor,project,q.get('id',[''])[0],int(q.get('offset',['0'])[0])))
        if action == 'analysis' and method == 'POST':
            op = body.get('operation')
            if op == 'health':
                record = self.record(actor, project, body.get('run_id'))
                return Response(analysis.quality([p['features'] for p in record['points']], record['request']['model']['features'], body.get('rules'), [p.get('time') for p in record['points']]))
            if op == 'labels':
                record = self.record(actor, project, body.get('run_id'))
                labels = [v['document'] for v in self.store.documents(actor, project, 'label') if v['document'].get('record_sha256') == record_identity(record)]
                return Response(analysis.labeled_candidates(record, labels, bool(body.get('include_draft'))))
            if op == 'derive':
                return Response(analysis.derive(body.get('points', []), body.get('transform')))
            if op == 'align':
                return Response(analysis.align(body.get('points', []), body.get('offset_seconds'), body.get('uncertainty_seconds')))
            if op == 'coverage':
                return Response(analysis.coverage(body.get('expected'), self.coverage_records(actor, project, body.get('runs')), body.get('regression_fraction', .05)))
            raise ProjectError('PROJECT_ANALYSIS_UNSUPPORTED')
        raise ProjectError('PROJECT_ROUTE_NOT_FOUND', 404)
