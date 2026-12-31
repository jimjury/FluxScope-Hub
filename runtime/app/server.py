import hashlib
import re
"""Loopback-only, dependency-free control server. ML runs in a selected subprocess."""
import json
import mimetypes
import os
from pathlib import Path
import secrets
import socket
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from app.storage import CODE_ROOT, ROOT, VERSION, archive, catalog, local, read_json, sha, snapshot, uid, write_json

from app.run_lock import held
from app import service_identity,diagnostics,workflow,live_capture,instrument_capture
from app.project_store import ProjectError

TOKEN = secrets.token_urlsafe(32)
LOCK = threading.RLock()
JOBS = {}
STARTED = time.time()
SERVICE_IDENTITY=None
PROJECT_API=None


def projects():
    global PROJECT_API
    from app.project_api import API
    with LOCK:
        if PROJECT_API is None or PROJECT_API.root != ROOT.resolve():
            PROJECT_API = API(sys.modules[__name__])
        return PROJECT_API


def project_root():
    if ROOT != CODE_ROOT:return ROOT
    return ROOT.parent if (CODE_ROOT.parent/'tools/share_vm.py').is_file() else ROOT


def process_identity():
    return SERVICE_IDENTITY or {'component':'inference','revision':'unknown'}


def failure_fields(folder):
    try:
        with (folder/'failure.json').open('rb') as stream:raw=stream.read(131073)
        if len(raw)>131072:return {}
        value=json.loads(raw)
        detail=value.get('diagnostic',{}) if isinstance(value,dict) else {}
        if not isinstance(detail,dict):return {}
        return diagnostics.safe_event({key:detail.get(key) for key in ('error_type','cause_type','errno','error_site')})
    except (OSError,ValueError,RecursionError):return {}


def inspect_file(body, out):
    write_json(out / 'request.json', body)
    p = subprocess.run([executable(body.get('python')), '-B', str(CODE_ROOT / 'app/worker.py'), str(out / 'request.json'), '--preview'],
                       cwd=str(ROOT), env=child_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, **subprocess_options())
    if p.returncode:
        error = read_json(out / 'failure.json', {})
        diagnostics.emit(project_root(),process_identity(),'preview','PREVIEW_FAILED',request_id=diagnostics.REQUEST_ID.get(),exit_code=p.returncode,**failure_fields(out))
        raise ValueError(error.get('error') or p.stderr.decode('utf-8', errors='replace')[-4000:])
    return read_json(out / 'preview.json')


def envs():
    candidates = {str(Path(sys.executable).resolve())}
    home = Path.home()
    known = [Path(sys.prefix), home / 'anaconda3', home / 'miniconda3', home / 'miniforge3',
             Path('F:/Anaconda'), Path('D:/Anaconda'), Path('C:/ProgramData/anaconda3')]
    if os.environ.get('CONDA_PREFIX'):
        known.append(Path(os.environ['CONDA_PREFIX']))
    envfile = home / '.conda/environments.txt'
    if envfile.is_file():
        known.extend(Path(x.strip()) for x in envfile.read_text(encoding='utf-8').splitlines() if x.strip())
    for folder in known:
        for p in [folder / 'python.exe', folder / 'bin/python']:
            if p.is_file():
                candidates.add(str(p.resolve()))
        if (folder / 'envs').is_dir():
            for p in (folder / 'envs').glob('*/python.exe'):
                candidates.add(str(p.resolve()))
            for p in (folder / 'envs').glob('*/bin/python'):
                candidates.add(str(p.resolve()))
    for p in (home / 'AppData/Local/Programs/Python').glob('*/python.exe'):
        candidates.add(str(p.resolve()))
    saved = read_json(ROOT / 'config/settings.json', {})
    if saved.get('python') and Path(saved['python']).is_file():
        candidates.add(saved['python'])
    return [{'path': p, 'name': Path(p).parent.name + ' · ' + p, 'current': p == sys.executable} for p in sorted(candidates)]


def executable(value):
    p = Path(value or sys.executable).expanduser().absolute()
    # Preserve a venv entry-point symlink; resolving it loses the environment on Linux.
    if os.environ.get('FLUXSCOPE_DATA_ROOT') and p != Path(sys.executable).absolute():
        raise ValueError('Huawei CPU service uses its configured interpreter only')
    if not p.is_file():
        raise ValueError('Python interpreter does not exist: ' + str(p))
    if 'python' not in p.name.lower() and 'pypy' not in p.name.lower():
        raise ValueError('Select a Python executable, not a conda command or environment directory')
    return str(p)


def subprocess_options():
    return {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}


def child_env():
    e = os.environ.copy()
    # The chosen interpreter must resolve its own packages, not the UI's runtime.
    e.pop('PYTHONPATH', None)
    e.pop('PYTHONHOME', None)
    e['PYTHONIOENCODING'] = 'utf-8'
    e['PYTHONDONTWRITEBYTECODE'] = '1'
    return e


def run_info(run_id):
    # Readers share the queue/spawn/reaper transaction, including reentrant callers.
    with LOCK:
        return _run_info_locked(run_id)


def _run_info_locked(run_id):
    if Path(run_id).name != run_id or not run_id.startswith('RUN_'):
        raise ValueError('Invalid run id')
    folder = local('runs/' + run_id)
    if not folder.is_dir():
        raise ValueError('Run not found')
    job = JOBS.get(run_id)
    exit_code = job['process'].poll() if job is not None else None
    alive = (job is not None and exit_code is None) or held(folder / '.worker.lock')
    # A dead worker has already persisted its terminal files. Read after checking
    # ownership so a just-written summary/failure cannot be mistaken for a crash.
    info = read_json(folder / 'runtime.json', {})
    summary = read_json(folder / 'summary.json')
    failure = read_json(folder / 'failure.json')
    if failure:
        status = 'failed'
    elif summary and alive:
        status = 'finalizing'
    elif summary:
        status = summary['status']
    elif job is not None and exit_code == 75:
        # The reaper will persist queued under LOCK; this observation must not
        # transiently report interruption or start another worker itself.
        status = 'queued'
    elif not alive and info.get('status')=='queued':
        status = 'queued'
    elif alive:
        status = 'paused' if read_json(folder / 'control.json', {}).get('paused') else ('running' if info else 'loading')
    else:
        status = 'interrupted'
    return {'id': run_id, 'status': status, 'runtime': info, 'summary': summary, 'failure': failure,
            'control': read_json(folder / 'control.json', {}), 'request': read_json(folder / 'request.json', {}),'manifest':read_json(folder/'run-manifest.json',None),'experiment_context':read_json(folder/'experiment-context.json',None)}


MAINTENANCE = {'nonce': None, 'until': 0}


def maintenance_active():
    return bool(MAINTENANCE['nonce'] and time.monotonic() < MAINTENANCE['until'])


def maintenance_clear():
    if maintenance_active():
        raise ProjectError('SERVICE_MAINTENANCE_RESERVED',409)


def maintenance_status():
    with LOCK:
        queued=sum(1 for p in (ROOT/'runs').glob('RUN_*') if read_json(p/'runtime.json',{}).get('status')=='queued' and not (p/'summary.json').exists() and not (p/'failure.json').exists())
        with live_capture.capture.lock:serial=live_capture.capture.port is not None
        instruments=sum(bool(v['active']) for v in instrument_capture.manager.status()['sessions'])
        batches=0
        if PROJECT_API is not None or (ROOT/'private/projects/projects.sqlite3').is_file():
            with projects().store.db() as db:
                batches=db.execute("SELECT COUNT(*) FROM batches WHERE state IN ('scheduled','waiting','running')").fetchone()[0]
        reasons={'worker':active_worker(),'queued':queued,'batches':batches,'serial':serial,'instruments':instruments}
        return {'format':'fluxscope.maintenance.v1','idle':not any(reasons.values()),'reasons':reasons,'reserved':maintenance_active()}


def maintenance_control(body):
    with LOCK:
        if body.get('action')=='release':
            if not secrets.compare_digest(str(body.get('nonce','')),str(MAINTENANCE['nonce'])):
                raise ProjectError('SERVICE_MAINTENANCE_CHANGED',409)
            MAINTENANCE.update(nonce=None,until=0);return {'released':True}
        if body.get('action')!='acquire':raise ValueError('Choose acquire or release')
        maintenance_clear();state=maintenance_status()
        if not state['idle']:raise ProjectError('SERVICE_TASKS_ACTIVE',409)
        nonce=secrets.token_hex(16);MAINTENANCE.update(nonce=nonce,until=time.monotonic()+180)
        return {'nonce':nonce,'seconds':180}


def active_worker():
    return any(j['process'].poll() is None for j in JOBS.values()) or held(ROOT / 'runs' / '.compute.lock')


def queue_worker_locked(run_id):
    folder=ROOT/'runs'/run_id
    request=read_json(folder/'request.json',{})
    if not request:raise ValueError('RESUME_REQUEST_MISSING')
    if request.get('imported_result'):raise ValueError('Imported result is view-only')
    # Recheck at worker dispatch, including time spent waiting behind another task.
    for path_key,hash_key in [('data_path','data_sha256'),('weight_path','weight_sha256')]:
        if request.get(hash_key) and sha(local(request[path_key]))!=request[hash_key]:raise ValueError('Queued resource content changed; restore the original resource')
    project_id=(request.get('batch_ref') or {}).get('project') or (request.get('project_ref') or {}).get('id')
    if project_id:
        project_api=projects();weight=next((w for w in catalog()['weights'] if w['id']==request.get('weight_id')),None)
        if not weight:raise ValueError('Queued project weight is no longer registered')
        project_api.admission_gate(project_id,weight,request.get('validation_only',False))
    interpreter=executable(request.get('python'))
    runtime=read_json(folder/'runtime.json',{}) or {}
    runtime.update(status='loading')
    write_json(folder/'runtime.json',runtime)
    log=(folder/'worker.log').open('a',encoding='utf-8')
    request_id=diagnostics.REQUEST_ID.get() or secrets.token_hex(16)
    diagnostic_identity=process_identity()
    try:
        process=subprocess.Popen([interpreter,'-u','-B',str(CODE_ROOT/'app/worker.py'),str(folder/'request.json')],
                                 cwd=str(ROOT),stdout=log,stderr=subprocess.STDOUT,env=child_env(),**subprocess_options())
    except Exception as error:
        diagnostics.emit(project_root(),diagnostic_identity,'worker_start','WORKER_START_FAILED',request_id=request_id,error_type=type(error).__name__)
        log.close()
        raise
    JOBS[run_id]={'process':process,'log':log}
    def reap():
        code=process.wait();log.close()
        detail=failure_fields(folder) if code not in (0,75) else {}
        diagnostics.emit(project_root(),diagnostic_identity,'worker_exit','WORKER_OK' if code==0 else 'WORKER_REQUEUED' if code==75 else 'WORKER_FAILED',request_id=request_id,exit_code=code,**detail)
        with LOCK:
            JOBS.pop(run_id,None)
            if code==75 and not (folder/'summary.json').exists() and not (folder/'failure.json').exists():
                r=read_json(folder/'runtime.json',{}) or {};r['status']='queued';write_json(folder/'runtime.json',r)
            # A process killed externally has no failure.json; retain interrupted data for recovery.
    threading.Thread(target=reap,daemon=True).start()


def start_next_locked():
    if maintenance_active() or active_worker():return
    waiting=[]
    for folder in (ROOT/'runs').glob('RUN_*'):
        runtime=read_json(folder/'runtime.json',{}) or {}
        if runtime.get('status')=='queued' and not (folder/'summary.json').exists() and not (folder/'failure.json').exists():
            waiting.append((runtime.get('queued_at',0),folder.name))
    for _,rid in sorted(waiting):
        folder=ROOT/'runs'/rid
        control=read_json(folder/'control.json',{}) or {}
        if control.get('stop'):
            write_json(folder/'summary.json',{'status':'stopped','processed':0,'total':0})
            continue
        try:
            queue_worker_locked(rid)
            return
        except Exception as exc:
            write_json(folder/'failure.json',{'status':'failed','error':'WORKER_START: '+str(exc)})


def recover_run(run_id):
    with LOCK:
        maintenance_clear()
        info=run_info(run_id)
        if info['status']!='interrupted':return {'id':run_id,'status':info['status']}
        folder=ROOT/'runs'/run_id
        request=info.get('request') or {}
        control=info.get('control') or {}
        if not request or request.get('imported_result') or control.get('stop'):raise ValueError('RESUME_NOT_ALLOWED')
        events=folder/'events.jsonl'
        if events.is_file() and events.stat().st_size:
            fingerprints=read_json(folder/'INPUT_SHA256.json',{}) or {}
            if not fingerprints.get('request') or not fingerprints.get('model'):
                raise ValueError('RESUME_LEGACY_CHECKPOINT: keep old record; start a new task')
        runtime=info.get('runtime') or {}
        runtime.update(status='queued',queued_at=time.time(),recovering=True)
        write_json(folder/'runtime.json',runtime)
        start_next_locked()
        return {'id':run_id,'status':run_info(run_id)['status']}


def queue_monitor(stop):
    # Automatic recovery is once per service startup; no infinite crash/retry loop.
    with LOCK:
        for folder in sorted((ROOT/'runs').glob('RUN_*')):
            try:
                info=run_info(folder.name)
                if info['status']=='interrupted' and (info.get('request') or {}).get('version')==VERSION:
                    recover_run(folder.name)
            except (OSError,ValueError,RuntimeError):
                pass
    while not stop.wait(1):
        try:
            projects().tick()
            with LOCK:start_next_locked()
        except (OSError,ValueError,RuntimeError):
            pass


def start_run(body):
    with LOCK:
        submission=workflow.validate_submission(body)
        if submission:
            previous_folder=ROOT/'runs'/('RUN_submission_'+submission)
            if previous_folder.exists():
                previous=read_json(previous_folder/'request.json',{})
                if previous.get('workflow_intent')!=workflow.intent(body):raise ValueError('Submission identity conflicts with another configuration')
                return {'id':previous_folder.name,'status':run_info(previous_folder.name)['status']}
        hub_job=body.get('hub_job');hub_intent=body.get('hub_intent')
        if hub_job is not None:
            if not isinstance(hub_job,str) or not re.fullmatch('[a-f0-9]{32}',hub_job) or not isinstance(hub_intent,str) or not re.fullmatch('[a-f0-9]{64}',hub_intent):raise ValueError('Invalid remote job identity')
            existing=ROOT/'runs'/('RUN_hub_'+hub_job)
            if existing.exists():
                previous=read_json(existing/'request.json',{})
                if previous.get('hub_job')!=hub_job or previous.get('hub_intent')!=hub_intent:raise ValueError('Remote task identity changed or incomplete')
                return {'id':existing.name,'status':run_info(existing.name)['status']}
        maintenance_clear()
        if body.get('project_ref'):
            project_api=projects();owner=project_api.store.actor(local=True)
            doc=project_api.store.get(owner,body['project_ref']['id']);assets={a['id']:a for a in doc.get('assets',[])}
            for key,group in [('weight_id','weights'),('dataset_id','datasets')]:
                item=next((r for r in catalog()[group] if r['id']==body.get(key)),None)
                if item is None or item['id'] not in assets or sha(local(item['path']))!=assets[item['id']]['sha256']:raise ValueError('Project resource has changed or is outside project scope')
            weight=next(r for r in catalog()['weights'] if r['id']==body['weight_id'])
            if body['project_ref'].get('alias_id'):
                _,frozen_alias=project_api.resolve_alias(owner,doc['id'],body['project_ref']['alias_id'],weight['id'])
                body=dict(body,weight_alias_ref=frozen_alias)
            body=dict(body,admission_ref=project_api.admission_gate(doc['id'],weight,body.get('validation_only',False)),project_ref={'id':doc['id'],'revision':doc['revision'],'alias_id':body['project_ref'].get('alias_id')})
        c = catalog()
        m = next((x for x in c['models'] if x['id'] == body.get('model_id')), None)
        w = next((x for x in c['weights'] if x['id'] == body.get('weight_id')), None)
        if not m or not w or w['model_id'] != m['id']:
            raise ValueError('Choose a compatible model and registered weight')
        if (m.get('imported') or w.get('imported')) and not body.get('trusted_model'):
            raise ValueError('Confirm that you trust the imported model/adapter before executing it')
        interpreter = executable(body.get('python'))
        d = next((x for x in c['datasets'] if x['id'] == body.get('dataset_id')), None)
        if not d and body.get('hub_upload'):
            rel=body['hub_upload']
            if not isinstance(rel,str) or not re.fullmatch(r'library/hub_uploads/[a-f0-9]{32}\.(csv|parquet)',rel):raise ValueError('Invalid uploaded dataset')
            p=local(rel)
            if (ROOT/'library'/'hub_uploads').resolve() not in p.parents or not p.is_file() or p.stat().st_size>8*1024**2:raise ValueError('Invalid uploaded dataset')
            d={'path':rel}
        if not d:
            raise ValueError('Choose a registered data file')
        if m.get('task_profile',{}).get('id')=='soh':
            if not w.get('experiment_id') or w['experiment_id']!=d.get('experiment_id'):
                raise ValueError('Select data and weights from the same experiment')
            from app.experiments import read,select
            select(read(local(d['path'])),body.get('group_selection'))
        req = dict(body, model=m, weight_path=w['path'], weight_sha256=w['sha256'],
                   data_path=d['path'], python=interpreter, version=VERSION)
        if m.get('task_profile',{}).get('id')=='soh':
            req['experiment_context_sha256']=sha(local(d['path']))
        if w.get('hub_sources'):
            req['resource_sources'] = w['hub_sources']
            if w['hub_sources']['data']['path_sha256'] != sha(local(req['data_path'])):
                raise ValueError('Data differs from selected mixed task; resolve resources again')
        local(req['data_path'])
        if req.get('scaler_path'):
            local(req['scaler_path'])
        resources=workflow.check(c,body,local,sha)['resources'] if not body.get('hub_upload') else []
        req['workflow_intent']=workflow.intent(body)
        req['data_sha256']=sha(local(req['data_path']))
        run_id = 'RUN_hub_'+hub_job if hub_job is not None else ('RUN_submission_'+submission if submission else 'RUN_' + uid())
        folder = ROOT / 'runs' / run_id
        import tempfile
        stage=Path(tempfile.mkdtemp(prefix='.prepare-'+run_id+'-',dir=ROOT/'runs'))
        try:
            req['manifest']=workflow.manifest(run_id,body,resources,process_identity())
            write_json(stage/'run-manifest.json',req['manifest'])
            write_json(stage/'request.json',req)
            write_json(stage/'control.json',{'speed':body.get('speed','1'),'paused':False,'stop':False})
            snapshot(stage/'snapshot')
            if m.get('plugin_path'):
                shutil.copy2(str(local(m['plugin_path'])),str(stage/'snapshot'/'plugin.py'))
            if m.get('task_profile',{}).get('id')=='soh':
                shutil.copyfile(local(d['path']),stage/'experiment-context.json')
                if sha(stage/'experiment-context.json')!=req['experiment_context_sha256']:raise ValueError('Experiment data changed while preparing the run')
            write_json(stage/'runtime.json',{'status':'queued','queued_at':time.time()})
            # The public submission ID appears only after all required files exist.
            stage.rename(folder)
        finally:
            if stage.exists():
                if stage.resolve().parent!=(ROOT/'runs').resolve() or not stage.name.startswith('.prepare-'+run_id+'-') or stage.is_symlink() or getattr(stage,'is_junction',lambda:False)():raise ValueError('Unsafe preparation directory')
                shutil.rmtree(stage)
        write_json(ROOT/'config/settings.json',{'python':interpreter})
        start_next_locked()
        return {'id':run_id,'status':run_info(run_id)['status']}


class Handler(BaseHTTPRequestHandler):
    server_version = 'FluxScope/1.0'

    def send_response(self, code, message=None):
        self.diagnostic_status=code
        super().send_response(code,message)
        if getattr(self,'request_id',None):self.send_header('X-Flux-Request-ID',self.request_id)

    def log_message(self, fmt, *args):
        pass

    def send_json(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(raw)

    def trusted(self):
        origin = self.headers.get('Origin')
        expected = 'http://' + self.headers.get('Host', '')
        host = self.headers.get('Host', '').split(':')[0]
        if host not in ['127.0.0.1', 'localhost'] or (origin and origin != expected):
            raise ValueError('Only the local FluxScope interface may access this server')
        if self.project_key() is not None:
            path=urllib.parse.urlsplit(self.path).path
            if path!='/api/projects' and not path.startswith('/api/projects/'):
                raise ProjectError('PROJECT_API_SCOPE',403)
            # Explicit project credentials are non-ambient authentication; the
            # project router validates role/scope without disclosing owner tokens.
            return
        if self.command == 'POST' and self.headers.get('X-Flux-Token') != TOKEN:
            raise ValueError('Refresh the local interface to renew its session token')

    def project_key(self):
        value=self.headers.get('X-Project-Key')
        if value is not None:return value
        auth=self.headers.get('Authorization','')
        return auth[7:] if auth.startswith('Bearer ') else None

    def project_request(self, parsed, body=None, binary=None):
        from app.project_store import ProjectError
        try:
            result=projects().dispatch(self.command,parsed.path,parsed.query,body,
                                      credential=self.project_key(),local=True,binary=binary,
                                      preview_sha=self.headers.get('X-Preview-SHA256'))
            self.send_response(result.status)
            self.send_header('Content-Type',result.content_type)
            self.send_header('Content-Length',str(len(result.raw)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers();self.wfile.write(result.raw)
        except ProjectError as error:
            self.diagnostic_code=str(error) if str(error) in diagnostics.CODES else 'PROJECT_REJECTED'
            self.diagnostic_error_type=type(error).__name__
            self.diagnostic_fields=diagnostics.exception_fields(error)
            self.send_json({'error':str(error)},error.status)

    @diagnostics.observed
    def do_GET(self):
        try:
            self.trusted()
            parsed = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(parsed.query)
            if parsed.path=='/api/projects' or parsed.path.startswith('/api/projects/'):
                return self.project_request(parsed)
            if parsed.path == '/health':
                return self.send_json({'service':'FluxScope inference','status':'ok','identity':self.server.identity})
            if parsed.path == '/api/maintenance':return self.send_json(maintenance_status())
            if parsed.path == '/api/bootstrap':
                return self.send_json({'token': TOKEN, 'capabilities':{'workflow':1,'live_bridge':1,'instruments':1,'projects':1,'durable_batches':1,'maintenance':1}, 'version': VERSION, 'catalog': catalog(), 'envs': envs(),
                                       'settings': read_json(ROOT / 'config/settings.json', {}), 'root': str(ROOT)})
            if parsed.path == '/api/hub/catalog':
                from app.hub import remote_catalog
                return self.send_json(remote_catalog())
            if parsed.path == '/api/live/device/samples':return self.send_json(live_capture.device_request('samples',query=parsed.query))
            if parsed.path == '/api/live/ports':
                return self.send_json(live_capture.capture.ports())
            if parsed.path == '/api/instruments/status':
                return self.send_json(instrument_capture.manager.status())
            if parsed.path == '/api/instruments/samples':
                return self.send_json(instrument_capture.manager.read(q.get('session',[''])[0],int(q.get('after',['0'])[0])))
            if parsed.path == '/api/live/samples':
                return self.send_json(live_capture.capture.read(q.get('session',[''])[0],int(q.get('after',['0'])[0])))
            if parsed.path == '/api/submission':
                value=q.get('id',[''])[0]
                if not re.fullmatch('[a-f0-9]{32}',value):raise ValueError('Invalid submission')
                folder=ROOT/'runs'/('RUN_submission_'+value)
                return self.send_json({'id':folder.name,'status':run_info(folder.name)['status'],'found':True} if folder.is_dir() else {'found':False})
            if parsed.path == '/api/envs':
                return self.send_json({'envs': envs()})
            if parsed.path == '/api/catalog':
                return self.send_json(catalog())
            if parsed.path == '/api/history':
                runs = []
                for p in sorted((p for p in (ROOT / 'runs').glob('RUN_*') if p.is_dir()), key=lambda p:((p/'request.json').stat().st_mtime_ns if (p/'request.json').exists() else p.stat().st_mtime_ns,p.name), reverse=True)[:100]:
                    r = run_info(p.name)
                    runs.append({'id': p.name, 'status': r['status'], 'summary': r['summary'],
                                 'model': r['request'].get('model', {}).get('name'), 'task_profile':r['request'].get('model',{}).get('task_profile'), 'dataset_id': r['request'].get('dataset_id')})
                return self.send_json(runs)
            if parsed.path == '/api/run':
                return self.send_json(run_info(q['id'][0]))
            if parsed.path == '/api/events':
                info = run_info(q['id'][0])
                p = ROOT / 'runs' / info['id'] / 'events.jsonl'
                offset = max(0, int(q.get('offset', ['0'])[0]))
                points = []
                if p.exists():
                    with p.open('rb') as stream:
                        stream.seek(offset)
                        for _ in range(2048):
                            line = stream.readline()
                            if not line or not line.endswith(b'\n'):
                                break
                            points.append(json.loads(line))
                            offset = stream.tell()
                return self.send_json({'points': points, 'offset': offset, 'status': info['status'],
                                       'runtime': info['runtime'], 'summary': info['summary'], 'failure': info['failure'],
                                       'more': p.exists() and offset < p.stat().st_size})
            if parsed.path == '/api/download':
                p = local(q['path'][0])
                if not (ROOT / 'runs' in p.parents or ROOT / 'packages' in p.parents or ROOT / 'docs' in p.parents):
                    raise ValueError('Only reports, run outputs and portable packages may be downloaded')
                return self.file(p, attachment=True)
            paths = {'/': CODE_ROOT / 'web/index.html', '/style.css': CODE_ROOT / 'web/style.css',
                     '/app.js': CODE_ROOT / 'web/app.js', '/gru-worker.js':CODE_ROOT/'browser/gru-worker.js', '/sohuda-kernel.js':CODE_ROOT/'browser/sohuda-kernel.js', **{('/'+name):CODE_ROOT/'web'/name for name in ['ui-theme.css','workbench-layout.css','workbench-refinement.css','workbench-layout.js','canvas-axis.js','correlation-core.js','correlation-ui.js','correlation-worker.js','resource-catalog.js','task-context.js','task-profiles.js','experiment-contract.js','task-profiles.css','experiment-tools.js','experiment-tools.css']}, '/hub-ui.js': CODE_ROOT / 'web/hub-ui.js', '/workspace-ui.js': CODE_ROOT / 'web/workspace-ui.js', **{('/'+n): CODE_ROOT/'web'/n for n in ('workflow-core.js','offline-report.js','workflow-ui.js','sd-client.js','submission.js','record-identity.js','analysis-plot.js','project-core.js','project-browser.js','project-ui.js','project-ui.css','instrument-ui.js','recording-ui.js')}, '/favicon.svg': CODE_ROOT / 'web/favicon.svg'}
            if parsed.path in paths:
                return self.file(paths[parsed.path])
            self.send_json({'error': 'Not found'}, 404)
        except Exception as exc:
            self.diagnostic_error_type=type(exc).__name__
            self.diagnostic_fields=diagnostics.exception_fields(exc)
            if isinstance(exc,ProjectError):self.diagnostic_code=str(exc) if str(exc) in diagnostics.CODES else 'PROJECT_REJECTED'
            self.send_json({'error': str(exc)}, getattr(exc,'status',400))

    def file(self, p, attachment=False):
        if not p.is_file():
            return self.send_json({'error': 'File not found'}, 404)
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(str(p))[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(p.stat().st_size))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if attachment:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + urllib.parse.quote(p.name))
        self.end_headers()
        with p.open('rb') as f:
            shutil.copyfileobj(f, self.wfile)

    @diagnostics.observed
    def do_POST(self):
        try:
            self.trusted()
            parsed = urllib.parse.urlparse(self.path)
            size = int(self.headers.get('Content-Length', 0))
            if size < 0 or size > 512 * 1024 ** 2:
                raise ValueError('Upload limit is 512 MiB per file')
            if parsed.path in ('/api/projects/capsule/preview','/api/projects/capsule/restore'):
                if not 0<size<=260*1024**2:raise ValueError('Project package exceeds 260 MiB')
                if self.headers.get('Content-Type','').split(';')[0]!='application/zip':raise ValueError('Project ZIP required')
                raw=self.rfile.read(size)
                if len(raw)!=size:raise ValueError('Project package upload interrupted')
                return self.project_request(parsed,binary=raw)
            if parsed.path == '/api/upload':
                name = urllib.parse.parse_qs(parsed.query).get('name', ['upload.bin'])[0]
                name = Path(name.replace('\\', '/')).name
                name = ''.join(c for c in name if c.isalnum() or c in '._-')[-160:] or 'upload.bin'
                p = ROOT / 'library/imported' / uid() / name
                p.parent.mkdir(parents=True)
                remaining = size
                with p.open('wb') as f:
                    while remaining:
                        part = self.rfile.read(min(1024 * 1024, remaining))
                        if not part:
                            raise ValueError('Upload was interrupted')
                        f.write(part)
                        remaining -= len(part)
                return self.send_json({'path': p.relative_to(ROOT).as_posix(), 'sha256': sha(p), 'name': name})
            if size > (32 if parsed.path=='/api/workflow/import-result' else 2) * 1024 ** 2:
                raise ValueError('JSON request is too large')
            body = json.loads(self.rfile.read(size) or '{}',parse_constant=lambda v:(_ for _ in ()).throw(ValueError('Non-finite JSON number')))
            if parsed.path=='/api/projects' or parsed.path.startswith('/api/projects/'):
                return self.project_request(parsed,body)
            if parsed.path == '/api/maintenance':return self.send_json(maintenance_control(body))
            if parsed.path == '/api/hub/resolve':
                from app.hub import resolve
                with LOCK:
                    if active_worker():
                        raise ValueError('Finish the active run before resolving resources')
                    return self.send_json(resolve(body))
            if parsed.path == '/api/hub/heartbeat':
                from app.hub import heartbeat
                return self.send_json(heartbeat(body.get('state', 'idle')))
            if parsed.path == '/api/live/device/session':return self.send_json(live_capture.device_request('session',body))
            if parsed.path == '/api/live/session':
                if body.get('action')=='start':
                    with LOCK:
                        maintenance_clear();return self.send_json(live_capture.capture.start(body.get('port'),body.get('baud')))
                if body.get('action')=='stop':return self.send_json(live_capture.capture.stop(body.get('session_id')))
                raise ValueError('Choose start or stop')
            if parsed.path == '/api/instruments/session':
                if self.headers.get('X-Project-Key'):raise ValueError('Instrument connections require the local owner')
                if body.get('action')=='start':
                    with LOCK:
                        maintenance_clear();return self.send_json(instrument_capture.manager.start(body.get('session_id'),body.get('profile'),body.get('connection'),body.get('max_seconds',3600),body.get('accept_retained',False)))
                if body.get('action')=='stop':return self.send_json(instrument_capture.manager.stop(body.get('session_id')))
                raise ValueError('Choose start or stop')
            if parsed.path == '/api/workflow/scaler':
                c=catalog();w=next((v for v in c['weights'] if v['id']==body.get('weight_id')),None)
                if not w or not w.get('scaler'):raise ValueError('Select a registered training scaler')
                p=local(w['scaler'])
                if p.stat().st_size>1024**2:raise ValueError('Scaler is too large')
                raw=p.read_bytes();return self.send_json({'scaler':json.loads(raw.decode('utf-8-sig')),'sha256':hashlib.sha256(raw).hexdigest()})
            if parsed.path == '/api/workflow/model':
                c=catalog();w=next((v for v in c['weights'] if v['id']==body.get('weight_id')),None)
                if not w or w['model_id']!=body.get('model_id'):raise ValueError('Choose matching model and weights')
                p=local(w['path'])
                if p.stat().st_size>32*1024**2:raise ValueError('Browser model is too large')
                raw=p.read_bytes();actual_sha=hashlib.sha256(raw).hexdigest()
                if w.get('sha256') and actual_sha!=w['sha256']:raise ValueError('Registered weight content changed')
                value=json.loads(raw.decode('utf-8-sig'))
                if not isinstance(value,dict) or value.get('format') not in ('fluxscope.gru.fp32.v1','fluxscope.sohuda.fp32.v1'):raise ValueError('Real-time browser inference requires compatible FLUX.JSON weights; choose capture-only for this model')
                return self.send_json({'model':value,'sha256':actual_sha})
            if parsed.path == '/api/workflow/import-result':
                record=workflow.validate_import(body.get('record'));run_id=record['id'];folder=ROOT/'runs'/run_id
                with LOCK:
                    if folder.exists():
                        existing=run_info(run_id)
                        if existing['request'].get('imported_result') and read_json(folder/'import-sha256.json')==hashlib.sha256(json.dumps(record,sort_keys=True,allow_nan=False).encode()).hexdigest():return self.send_json({'id':run_id})
                        raise ValueError('Run already exists')
                    folder.mkdir(parents=True)
                    try:
                        write_json(folder/'import-sha256.json',hashlib.sha256(json.dumps(record,sort_keys=True,allow_nan=False).encode()).hexdigest());write_json(folder/'request.json',record['request']);write_json(folder/'runtime.json',record.get('runtime',{}));write_json(folder/'summary.json',dict(record.get('summary') or {},status=record['status']))
                        with (folder/'events.jsonl').open('w',encoding='utf-8') as stream:
                            for point in record['points']:stream.write(json.dumps(point,allow_nan=False)+'\n')
                        workflow.write_import_csv(folder,record)
                        if record.get('manifest'):write_json(folder/'run-manifest.json',record['manifest'])
                        if record.get('experiment_context'):write_json(folder/'experiment-context.json',record['experiment_context'])
                    except Exception:
                        shutil.rmtree(folder);raise
                return self.send_json({'id':run_id})
            if parsed.path == '/api/workflow/check':
                with LOCK:return self.send_json(workflow.check(catalog(),body,local,sha))
            if parsed.path == '/api/probe':
                p = subprocess.run([executable(body.get('python')), '-B', str(CODE_ROOT / 'app/probe.py')], cwd=str(ROOT),
                                   env=child_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, **subprocess_options())
                if p.returncode:
                    raise ValueError(p.stderr.decode('utf-8', errors='replace')[-4000:])
                return self.send_json(json.loads(p.stdout.decode('utf-8').strip().splitlines()[-1]))
            if parsed.path == '/api/preview':
                local(body['data_path'])
                if body.get('chart_preview') is True:
                    # Browsing values does not leave another copy of the data in the run archive.
                    with tempfile.TemporaryDirectory(prefix='fluxscope-preview-') as directory:
                        return self.send_json(inspect_file(body, Path(directory)))
                out = ROOT / 'runs' / ('INSPECT_' + uid())
                out.mkdir(parents=True)
                snapshot(out / 'snapshot')
                return self.send_json(inspect_file(body, out))
            if parsed.path == '/api/start':
                return self.send_json(start_run(body))
            if parsed.path == '/api/data-quality':
                c=catalog();d=next((x for x in c['datasets'] if x['id']==body.get('dataset_id')),None);m=next((x for x in c['models'] if x['id']==body.get('model_id')),None)
                if not d or not m:raise ValueError('Select registered data and model')
                request=dict(body,data_path=d['path'],format=d.get('format',{}),features=m['features'],quality=True)
                with tempfile.TemporaryDirectory(prefix='fluxscope-quality-') as directory:
                    result=inspect_file(request,Path(directory))
                mismatches=[]
                for feature,unit in m.get('feature_units',{}).items():
                    column=body.get('mapping',{}).get(feature,feature);actual=d.get('column_units',{}).get(column)
                    if actual is not None and str(actual).strip()!=str(unit).strip():mismatches.append({'feature':feature,'expected':unit,'actual':actual})
                result['unit_mismatches']=mismatches;result['issues']+=len(mismatches)
                return self.send_json(result)
            if parsed.path == '/api/experiment-context':
                if body.get('run_id'):
                    info=run_info(body['run_id']);req=info['request']
                    if info.get('experiment_context'):return self.send_json(info['experiment_context'])
                    if req.get('model',{}).get('task_profile',{}).get('id')!='soh':raise ValueError('Not an experiment run')
                    p=local(req['data_path'])
                    if not req.get('experiment_context_sha256') or sha(p)!=req['experiment_context_sha256']:raise ValueError('Original experiment data changed; restore the original resource')
                    from app.experiments import read
                    return self.send_json(read(p))
                c=catalog();d=next((x for x in c['datasets'] if x['id']==body.get('dataset_id')),None)
                if not d:raise ValueError('Choose a registered experiment dataset')
                from app.experiments import read
                return self.send_json(read(local(d['path'])))
            if parsed.path == '/api/recover':
                return self.send_json(recover_run(body.get('id','')))
            if parsed.path == '/api/delete-run':
                with LOCK:
                    info = run_info(body['id'])
                    job = JOBS.get(info['id'])
                    if info['status'] in ('queued','loading','running','paused','finalizing') or (job and job['process'].poll() is None):
                        raise ValueError('运行或排队中，请先停止后删除')
                    source = local('runs/' + info['id'])
                    destination = local('Archive/deleted_runs/' + uid() + '/' + info['id'])
                    destination.parent.mkdir(parents=True, exist_ok=False)
                    shutil.move(str(source), str(destination))
                    JOBS.pop(info['id'], None)
                    return self.send_json({'deleted': info['id'], 'recoverable': True,
                                           'archive': destination.relative_to(ROOT).as_posix()})
            if parsed.path == '/api/control':
                with LOCK:
                    info = run_info(body['id'])
                    control = info['control']
                    job = JOBS.get(info['id'])
                    if info['status'] not in ('queued','loading','running','paused') or control.get('stop'):
                        raise ValueError('此运行已结束，不能继续。')
                    control.update({k: body[k] for k in ['paused', 'speed'] if k in body})
                    if body.get('stop'):
                        control.update(stop=True, paused=False)
                    write_json(ROOT / 'runs' / info['id'] / 'control.json', control)
                    return self.send_json(control)
            if parsed.path == '/api/import-data':
                with LOCK:
                    p = local(body['path'])
                    if not p.is_file():
                        raise ValueError('Upload the data file first')
                    d = {'id': 'custom/' + uid(), 'name': body.get('name') or p.name,
                         'dataset': 'custom', 'temperature': '', 'condition': '', 'kind': body.get('kind', 'raw'),
                         'path': body['path'], 'columns': body['columns'], 'rows': body.get('rows'),
                         'target': body.get('target', ''), 'time': body.get('time', ''),
                         'numeric': body.get('numeric', {}),
                         'warmup': 0, 'target_factor': 1, 'format': body.get('format', {}), 'imported': True}
                    if p.suffix.lower()=='.json':
                        candidate=read_json(p)
                        if isinstance(candidate,dict) and candidate.get('format')=='fluxscope.experiment.v1':
                            from app.experiments import validate
                            validate(candidate)
                            d.update(task_profile=candidate['task_profile'],experiment_id=candidate.get('experiment_id'),target='SOH',target_factor=100,time='')
                    c = catalog()
                    c['datasets'].append(d)
                    archive(ROOT / 'config/catalog.json', 'import_data')
                    write_json(ROOT / 'config/catalog.json', c)
                    return self.send_json(d)
            if parsed.path == '/api/import-model':
                with LOCK:
                    from app.contract import output_specs, input_columns
                    p = local(body['weight_path'])
                    if not p.is_file():
                        raise ValueError('Upload a weight file first')
                    c = catalog()
                    existing = next((x for x in c['models'] if x['id'] == body.get('existing_model_id')), None)
                    if body.get('existing_model_id') and not existing:
                        raise ValueError('找不到所选模型定义。')
                    adapter = existing['adapter'] if existing else body.get('adapter', 'builtin')
                    if adapter not in ['builtin', 'torchscript', 'onnx', 'python']:
                        raise ValueError('Unknown model adapter')
                    manifest = None
                    if p.name.lower().endswith('.flux.json'):
                        manifest = read_json(p)
                        if manifest.get('format') not in ('fluxscope.gru.fp32.v1','fluxscope.sohuda.fp32.v1'):
                            raise ValueError('无法识别 .flux.json 模型格式。')
                        if existing:
                            raise ValueError('自带声明的 .flux.json 请用「新建模型定义」自动登记。')
                        adapter = 'builtin'
                    arch = ('SOHUDA' if manifest.get('format')=='fluxscope.sohuda.fp32.v1' else 'GRU') if manifest is not None else (
                        existing.get('architecture') if existing else body.get('architecture', 'GRU' if adapter == 'builtin' else ''))
                    arch = (str(arch or '').strip() or {'onnx': 'ONNX', 'torchscript': 'TorchScript', 'python': '自定义'}.get(adapter, 'GRU'))
                    if adapter == 'builtin' and arch not in {'GRU', 'LSTM', 'BiLSTM', 'CNN', 'TCN', 'Transformer','SOHUDA'}:
                        raise ValueError('未内置此架构。请改用 TorchScript、ONNX 或 Python 适配器。')
                    features = (manifest.get('features') if manifest is not None else existing['features'] if existing
                                else [s.strip() for s in body.get('features', '').split(',') if s.strip()])
                    input_columns({'features': features}, {})
                    if adapter == 'python' and not local(body.get('plugin_path', '')).is_file():
                        raise ValueError('Upload the Python adapter .py file')
                    if body.get('scaler_path'):
                        scaler = read_json(local(body['scaler_path']))
                        if not all(k in scaler.get('offset', {}) and k in scaler.get('scale', {}) and float(scaler['scale'][k]) != 0 for k in features):
                            raise ValueError('Scaler needs nonzero scale and offset for every feature')
                    mid = existing['id'] if existing else 'custom_' + uid()
                    m = existing or {'id': mid, 'name': body.get('name') or p.stem, 'adapter': adapter,
                         'architecture': arch, 'features': features,
                         'output_factor': (manifest if manifest is not None else body).get('output_factor', 1),
                         'output_unit': (manifest if manifest is not None else body).get('output_unit', ''),
                         'output_name': (manifest if manifest is not None else body).get('output_name') or '',
                         'plugin_path': body.get('plugin_path'), 'imported': True, 'description': '用户导入 · ' + adapter}
                    w = {'id': 'weight_' + uid(), 'model_id': mid, 'name': p.name, 'collection': '用户导入',
                         'path': body['weight_path'], 'sha256': sha(p), 'warmup': int((manifest if manifest is not None else body).get('warmup', 0)),
                         'scaler': body.get('scaler_path'), 'dataset': 'custom', 'condition': '', 'temperature': '', 'imported': True}
                    if manifest is not None and manifest.get('experiment_id'):
                        w['experiment_id']=manifest['experiment_id']
                    if not existing:
                        metadata = manifest if manifest is not None else body
                        if 'outputs' in metadata:
                            m['outputs'] = metadata['outputs']
                            m['outputs'] = output_specs(m)
                        elif manifest is None:
                            m['outputs'] = [{'id': 'prediction', 'label': m['output_name'] or '预测值',
                                             'unit': m['output_unit'], 'factor': m['output_factor']}]
                            m['outputs'] = output_specs(m)
                        specs = output_specs(m)
                        if manifest is not None and manifest.get('task_profile'):
                            m['task_profile']=manifest['task_profile']
                        if adapter == 'builtin' and arch not in {'GRU', 'LSTM','SOHUDA'} and (len(features) != 3 or len(specs) != 1):
                            raise ValueError('此内置结构要求 3 个输入、1 个输出。其他维度请使用导出模型或适配器。')
                        if manifest is not None:
                            tensors = manifest.get('tensors', {})
                            if (arch!='SOHUDA' and tensors.get('proj.0.weight', {}).get('shape', [None, None])[-1] != len(features)
                                    or tensors.get('regressor.3.bias' if arch=='SOHUDA' else 'head.3.bias', {}).get('shape') != [len(specs)]):
                                raise ValueError('权重维度与声明的输入或输出不符。')
                            if not w['scaler'] and manifest.get('scaler') is not None:
                                scaler_path = Path(body['weight_path']).with_name('embedded-scaler.json').as_posix()
                                write_json(local(scaler_path), manifest['scaler'])
                                w['scaler'] = scaler_path
                        c['models'].append(m)
                    c['weights'].append(w)
                    archive(ROOT / 'config/catalog.json', 'import_model')
                    write_json(ROOT / 'config/catalog.json', c)
                    return self.send_json({'model': m, 'weight': w})
            if parsed.path == '/api/archive-weight':
                with LOCK:
                    if active_worker():
                        raise ValueError('Finish the active run before changing resource registration')
                    c = catalog()
                    w = next((x for x in c['weights'] if x['id'] == body.get('id')), None)
                    if not w or not w.get('imported'):
                        raise ValueError('Only user-imported weight registrations can be archived from this interface')
                    saved = archive(ROOT / 'config/catalog.json', 'archive_weight')
                    c['weights'] = [x for x in c['weights'] if x['id'] != w['id']]
                    write_json(ROOT / 'config/catalog.json', c)
                    return self.send_json({'archived': w, 'snapshot': saved, 'files_preserved': True})
            if parsed.path == '/api/package':
                from app.bundler import package
                p = package()
                return self.send_json({'path': p.relative_to(ROOT).as_posix(), 'bytes': p.stat().st_size})
            self.send_json({'error': 'Not found'}, 404)
        except subprocess.TimeoutExpired:
            self.diagnostic_error_type='TimeoutExpired'
            self.send_json({'error': 'Selected environment did not finish within 60 seconds; inspect its installation and dependencies'}, 400)
        except Exception as exc:
            self.diagnostic_error_type=type(exc).__name__
            self.diagnostic_fields=diagnostics.exception_fields(exc)
            if isinstance(exc,ProjectError):self.diagnostic_code=str(exc) if str(exc) in diagnostics.CODES else 'PROJECT_REJECTED'
            self.send_json({'error': str(exc)}, getattr(exc,'status',400))


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self,*args,**kwargs):
        global SERVICE_IDENTITY
        code_project=CODE_ROOT.parent if (CODE_ROOT.parent/'tools/share_vm.py').is_file() else CODE_ROOT
        self.identity=service_identity.capture(code_project,'inference')
        SERVICE_IDENTITY=self.identity
        self.diagnostic_root=project_root()
        identity=self.identity;root=self.diagnostic_root
        instrument_capture.manager.on_event=lambda code,fields:diagnostics.emit(root,identity,'capture',code,**fields)
        super().__init__(*args,**kwargs)
        diagnostics.emit(self.diagnostic_root,self.identity,'startup','LISTENING')

    def server_close(self):
        global SERVICE_IDENTITY
        try:return super().server_close()
        finally:
            if SERVICE_IDENTITY is self.identity:SERVICE_IDENTITY=None

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port=8879, open_browser=True):
    (ROOT / 'runs').mkdir(exist_ok=True)
    (ROOT / 'reports').mkdir(exist_ok=True)
    (ROOT / 'Archive').mkdir(exist_ok=True)
    server = LocalServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    stop_queue=threading.Event()
    threading.Thread(target=queue_monitor,args=(stop_queue,),daemon=True).start()
    url = 'http://127.0.0.1:' + str(server.server_port)
    print('FluxScope ' + VERSION + ' | ' + url, flush=True)
    if open_browser:
        threading.Timer(.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_queue.set()
        instrument_capture.manager.shutdown()
        server.server_close()
