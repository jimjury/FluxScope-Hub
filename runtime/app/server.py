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
from app.storage import ROOT, VERSION, archive, catalog, local, read_json, sha, snapshot, uid, write_json

from app.run_lock import held
from app import service_identity,diagnostics,workflow,live_capture

TOKEN = secrets.token_urlsafe(32)
LOCK = threading.RLock()
JOBS = {}
STARTED = time.time()
SERVICE_IDENTITY=None


def project_root():
    return ROOT.parent if (ROOT.parent/'tools/share_vm.py').is_file() else ROOT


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
    p = subprocess.run([executable(body.get('python')), '-B', str(ROOT / 'app/worker.py'), str(out / 'request.json'), '--preview'],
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
    p = Path(value or sys.executable).expanduser().resolve()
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


def active_worker():
    return any(j['process'].poll() is None for j in JOBS.values()) or held(ROOT / 'runs' / '.compute.lock')


def queue_worker_locked(run_id):
    folder=ROOT/'runs'/run_id
    request=read_json(folder/'request.json',{})
    if not request:raise ValueError('RESUME_REQUEST_MISSING')
    if request.get('imported_result'):raise ValueError('Imported result is view-only')
    interpreter=executable(request.get('python'))
    runtime=read_json(folder/'runtime.json',{}) or {}
    runtime.update(status='loading')
    write_json(folder/'runtime.json',runtime)
    log=(folder/'worker.log').open('a',encoding='utf-8')
    request_id=diagnostics.REQUEST_ID.get() or secrets.token_hex(16)
    diagnostic_identity=process_identity()
    try:
        process=subprocess.Popen([interpreter,'-u','-B',str(ROOT/'app/worker.py'),str(folder/'request.json')],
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
    if active_worker():return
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
        folder.mkdir(parents=True)
        req['manifest']=workflow.manifest(run_id,body,resources,process_identity())
        write_json(folder/'run-manifest.json',req['manifest'])
        write_json(folder / 'request.json', req)
        write_json(folder / 'control.json', {'speed': body.get('speed', '1'), 'paused': False, 'stop': False})
        snapshot(folder / 'snapshot')
        if m.get('plugin_path'):
            plugin = local(m['plugin_path'])
            shutil.copy2(str(plugin), str(folder / 'snapshot' / 'plugin.py'))
        write_json(folder/'runtime.json',{'status':'queued','queued_at':time.time()})
        write_json(ROOT / 'config/settings.json', {'python': interpreter})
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
        if self.command == 'POST' and self.headers.get('X-Flux-Token') != TOKEN:
            raise ValueError('Refresh the local interface to renew its session token')

    @diagnostics.observed
    def do_GET(self):
        try:
            self.trusted()
            parsed = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(parsed.query)
            if parsed.path == '/health':
                return self.send_json({'service':'FluxScope inference','status':'ok','identity':self.server.identity})
            if parsed.path == '/api/bootstrap':
                return self.send_json({'token': TOKEN, 'capabilities':{'workflow':1,'live_bridge':1}, 'version': VERSION, 'catalog': catalog(), 'envs': envs(),
                                       'settings': read_json(ROOT / 'config/settings.json', {}), 'root': str(ROOT)})
            if parsed.path == '/api/hub/catalog':
                from app.hub import remote_catalog
                return self.send_json(remote_catalog())
            if parsed.path == '/api/live/device/samples':return self.send_json(live_capture.device_request('samples',query=parsed.query))
            if parsed.path == '/api/live/ports':
                return self.send_json(live_capture.capture.ports())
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
            paths = {'/': ROOT / 'web/index.html', '/style.css': ROOT / 'web/style.css',
                     '/app.js': ROOT / 'web/app.js', '/gru-worker.js':ROOT/'browser/gru-worker.js', '/sohuda-kernel.js':ROOT/'browser/sohuda-kernel.js', **{('/'+name):ROOT/'web'/name for name in ['resource-catalog.js','task-context.js','task-profiles.js','experiment-contract.js','task-profiles.css','experiment-tools.js','experiment-tools.css']}, '/hub-ui.js': ROOT / 'web/hub-ui.js', '/workspace-ui.js': ROOT / 'web/workspace-ui.js', **{('/'+n): ROOT/'web'/n for n in ('workflow-core.js','offline-report.js','workflow-ui.js','sd-client.js','submission.js')}, '/favicon.svg': ROOT / 'web/favicon.svg'}
            if parsed.path in paths:
                return self.file(paths[parsed.path])
            self.send_json({'error': 'Not found'}, 404)
        except Exception as exc:
            self.diagnostic_error_type=type(exc).__name__
            self.send_json({'error': str(exc)}, 400)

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
                if body.get('action')=='start':return self.send_json(live_capture.capture.start(body.get('port'),body.get('baud')))
                if body.get('action')=='stop':return self.send_json(live_capture.capture.stop(body.get('session_id')))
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
                p = subprocess.run([executable(body.get('python')), '-B', str(ROOT / 'app/probe.py')], cwd=str(ROOT),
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
            self.send_json({'error': str(exc)}, 400)


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self,*args,**kwargs):
        global SERVICE_IDENTITY
        self.identity=service_identity.capture(project_root(),'inference')
        SERVICE_IDENTITY=self.identity
        self.diagnostic_root=project_root()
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
        server.server_close()
