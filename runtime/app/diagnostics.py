"""Bounded, allowlisted support evidence. No raw exceptions, URLs or user payloads."""
from contextvars import ContextVar
import functools
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
import tempfile
from urllib.parse import urlsplit
import zipfile
import traceback

REQUEST_ID = ContextVar('fluxscope_request_id', default='')
_lock = threading.Lock()
LIMIT = 512 * 1024
ROUTES = {'/health': 'health', '/api/resources': 'catalog', '/api/jobs': 'job',
          '/api/bootstrap': 'bootstrap', '/api/events': 'events', '/api/run': 'run',
          '/api/history': 'history', '/api/download': 'download'}
FIELDS = {'time', 'component', 'revision', 'version', 'instance', 'request_id', 'method',
          'route', 'status', 'ms', 'phase', 'code', 'error_type', 'cause_type','errno','error_site','exit_code'}
SITES={'manager.py','common.py','system_status.py','service_identity.py','diagnostics.py','releases.py','component_status.py','pc.py','flasher.py','server.py','remote_compute.py','share_vm.py','ota_mirror.py','ota_package.py','request.py','client.py','ssl.py'}
COMPONENTS={'resource','inference','manager','pc','flasher','source','ota','funnel','esp32'}
PHASES=set(ROUTES.values())|{'ota','blob','other','startup','operation','worker_start','worker_exit','local_catalog','public_catalog','check_source','update_source','check_release','update_software','download','flash','network','mirror'}
CODES={'OK','LISTENING','GUI_STARTED','HTTP_ERROR','REQUEST_EXCEPTION','OPERATION_FAILED','WORKER_START_FAILED','WORKER_OK','WORKER_REQUEUED','WORKER_FAILED','JOB_REJECTED','JOB_INVALID','JOB_LOCAL_SERVICE','JOB_BODY','JOB_RESOURCE','JOB_LOCAL_SIZE','JOB_LOCAL_REJECTED','JOB_LOCAL_OFFLINE','COMPUTE_DISABLED','COMPUTE_AUTH','OTA_VERIFY_FAILED','OTA_FILE_UNREADABLE','OTA_PAYLOAD_MISMATCH','OTA_MANIFEST_INVALID','OTA_INDEX_INVALID','OTA_SIGNATURE_FORMAT','OTA_PATH_UNSAFE','OTA_FILE_SIZE','OTA_FILE_CHANGED','NOT_CHECKED'}
ERROR_TYPES={'OSError','FileNotFoundError','PermissionError','ValueError','TypeError','KeyError','TimeoutError','TimeoutExpired','RuntimeError','ConnectionError','ConnectionResetError','BrokenPipeError','URLError','HTTPError','JSONDecodeError','JobError','MirrorUnavailable','InvalidSignature','ImportError','ModuleNotFoundError','AssertionError','NotImplementedError'}
ERROR_TYPES.update({'ConnectionRefusedError','ConnectionAbortedError','SSLError','SSLCertVerificationError','gaierror','AttributeError'})
CODES.update({'PREVIEW_FAILED','FUNNEL_DISCOVERY_FAILED','FUNNEL_STATUS_FAILED','FUNNEL_CONFIG_CONFLICT'})
PHASES.add('preview')
SITES.add('worker.py')
CODES.update({'OTA_SIGNATURE_INVALID','OTA_FILE_INVALID','FUNNEL_CHECK_FAILED','FUNNEL_PUBLIC_UNREACHABLE','FUNNEL_INSTANCE_MISMATCH','CLIENT_DISCONNECTED','HEALTH_UNREACHABLE'})
CODES.update({'OPERATION_STARTED','OPERATION_OK'})
CODES.add('STATUS_CHECK_FAILED')
JOB_CODES=frozenset({'COMPUTE_AUTH','COMPUTE_DISABLED','JOB_ACTION','JOB_ALREADY_STARTED','JOB_BODY','JOB_BUILTIN_ONLY','JOB_CATALOG_CHANGED','JOB_CONTEXT_CHANGED','JOB_CONTEXT_OFFSET','JOB_CONTEXT_RESOURCE','JOB_CONTEXT_UNAVAILABLE','JOB_DIMENSION_LIMIT','JOB_EXPERIMENT_SELECTION','JOB_FEATURES','JOB_FILE','JOB_HISTORY_OFFSET','JOB_ID','JOB_INTENT_CHANGED','JOB_LOCAL_OFFLINE','JOB_LOCAL_ONLY','JOB_LOCAL_REJECTED','JOB_LOCAL_SIZE','JOB_MODEL_WEIGHT','JOB_NOT_FINISHED','JOB_RATE','JOB_REGISTERED_EXPERIMENT_REQUIRED','JOB_RESOURCE','JOB_RESULT','JOB_RESULT_CHANGED','JOB_RESULT_INTEGRITY','JOB_RESULT_LIMIT','JOB_RESULT_OFFSET','JOB_RESULT_PAGE_SIZE','JOB_RUN_ID','JOB_SAMPLE_STRIDE','JOB_UNKNOWN','JOB_UPLOAD_CHANGED','JOB_UPLOAD_CHUNK','JOB_UPLOAD_DATA','JOB_UPLOAD_OFFSET','JOB_UPLOAD_PATH','JOB_UPLOAD_QUOTA','JOB_UPLOAD_SIZE','JOB_USE_NORMALIZED'})
CODES.update(JOB_CODES)
STATE_CODES={'CURRENT','RESTART_REQUIRED','LEGACY_UNVERIFIED','WRONG_PROJECT','WRONG_SERVICE','INVALID_HEALTH','UNREACHABLE','NOT_INSTALLED','UNVERIFIED','NOT_RUNNING','RUNNING','REOPEN_REQUIRED','VERIFIED','NO_RECEIPT','MODIFIED','INVALID_RECEIPT','NOT_CHECKED','COMPLETE','MISSING','CONNECTED','DISABLED','FAILED'}
ACTION_PHASES={'启动服务':'startup','重启服务':'startup','同步固件镜像':'mirror','检测更新':'check_release','应用更新':'update_source','更新软件':'update_software','连接诊断':'network','检测连接':'network','开启 Funnel':'network','关闭 Funnel':'network','导入资源':'catalog','准备浏览器模型':'catalog','准备 Parquet 缓存':'catalog','检测烧录引擎':'flash'}


def route_name(path):
    path = urlsplit(path).path
    return ROUTES.get(path, 'ota' if path.startswith('/api/ota/') else
                      'blob' if path.startswith('/api/blobs/') else 'other')


def safe_event(value):
    result = {}
    if not isinstance(value, dict):
        return result
    for key in FIELDS:
        if key not in value:continue
        v = value.get(key)
        if key in ('time', 'ms') and type(v) in (int, float) and 0 <= v < 10**14:
            result[key] = v
        elif key in ('status', 'errno') and type(v) is int and -1 <= v <= 65535:
            result[key] = v
        elif key=='exit_code' and type(v) is int and -(2**31)<=v<2**32:result[key]=v
        elif key in ('instance', 'request_id') and isinstance(v, str) and re.fullmatch('[a-f0-9]{32}', v):
            result[key] = v
        elif key == 'revision' and isinstance(v, str) and re.fullmatch('[a-f0-9]{40}|unknown|development', v):
            result[key] = v
        elif key == 'version' and isinstance(v, str) and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', v):
            result[key] = v
        elif key=='error_site' and isinstance(v,str) and ':' in v and v.rsplit(':',1)[0] in SITES and v.rsplit(':',1)[1].isdigit():result[key]=v
        elif key in ('component','method','route','phase','code','error_type','cause_type'):
            choices={'component':COMPONENTS,'method':{'GET','POST','HEAD'},'route':set(ROUTES.values())|{'ota','blob','other'},'phase':PHASES,'code':CODES,'error_type':ERROR_TYPES,'cause_type':ERROR_TYPES}[key]
            if isinstance(v,str) and v in choices:result[key]=v
            elif key=='code':result[key]='UNCLASSIFIED_ERROR'
            elif key in ('error_type','cause_type') and v:result[key]='Exception'
    return result


def exception_fields(error):
    site=''
    for frame in traceback.extract_tb(error.__traceback__):
        name=Path(frame.filename).name
        if name in SITES:site=name+':'+str(frame.lineno)
    cause=error.__cause__ or getattr(error,'reason',None)
    cause=cause if isinstance(cause,BaseException) else None
    number=getattr(error,'errno',None)
    return {'error_type':type(error).__name__,'cause_type':type(cause).__name__ if cause else None,
            'errno':number if number is not None else getattr(cause,'errno',None),'error_site':site}


def emit(root, identity, phase, code, **fields):
    row = safe_event(dict(identity, time=time.time(), phase=phase, code=code, **fields))
    role = identity.get('component', '')
    if role not in ('resource', 'inference', 'manager', 'pc', 'flasher'):
        return False
    try:
        path = Path(root) / 'private/diagnostics' / (role + '.jsonl')
        path.parent.mkdir(parents=True, exist_ok=True)
        with _lock:
            if path.exists() and path.stat().st_size >= LIMIT:
                path.replace(path.with_suffix('.previous'))
            with path.open('a', encoding='utf-8') as out:
                out.write(json.dumps(row, ensure_ascii=True, allow_nan=False) + '\n')
        return True
    except (OSError, ValueError):
        # Diagnostics must not interrupt inference, downloads or update rollback.
        return False


def observed(method):
    """Correlate both HTTP services without logging headers, body or query strings."""
    @functools.wraps(method)
    def wrapped(self, *args, **kwargs):
        incoming = self.headers.get('X-Flux-Request-ID', '')
        self.request_id = incoming if re.fullmatch('[a-f0-9]{32}', incoming) else secrets.token_hex(16)
        token = REQUEST_ID.set(self.request_id)
        self.diagnostic_status = 0
        self.diagnostic_code = 'OK'
        self.diagnostic_error_type = ''
        self.diagnostic_fields={}
        start = time.monotonic()
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            self.diagnostic_code = 'REQUEST_EXCEPTION'
            self.diagnostic_error_type = type(error).__name__
            self.diagnostic_fields=exception_fields(error)
            raise
        finally:
            identity = getattr(self.server, 'identity', {})
            root = getattr(self.server, 'diagnostic_root', None)
            status = getattr(self, 'diagnostic_status', 0)
            if root:
                emit(root, identity, route_name(self.path),
                     self.diagnostic_code if self.diagnostic_code != 'OK' else 'HTTP_ERROR' if status >= 400 or status == 0 else 'OK',
                     request_id=self.request_id, method=self.command, route=route_name(self.path),
                     status=status, ms=round((time.monotonic() - start) * 1000, 2),
                     error_type=self.diagnostic_error_type,**{k:v for k,v in self.diagnostic_fields.items() if k!='error_type'})
            REQUEST_ID.reset(token)
    return wrapped


def export_bundle(root, destination, snapshot, additional_roots=()):
    """Only explicitly approved status fields; never archive directories recursively."""
    root = Path(root)
    rows = []
    paths=[Path(base)/'private/diagnostics'/(role+suffix) for base in (root,*additional_roots) for role in ('resource','inference','manager','pc','flasher') for suffix in ('.previous','.jsonl')]
    for path in paths[:20]:
            role=path.stem
            try:
                with path.open('rb') as stream:
                    stream.seek(max(0, path.stat().st_size - LIMIT))
                    if stream.tell():
                        stream.readline()
                    for raw in stream:
                        if len(raw) > 4096:
                            continue
                        try:
                            event = safe_event(json.loads(raw))
                            if event.get('component') == role:
                                rows.append(event)
                        except (ValueError, RecursionError):
                            pass
            except OSError:
                pass
    clean = []
    for row in snapshot.get('components', [])[:16]:
        # UI labels and local paths are deliberately excluded from exported status.
        if row.get('component') not in COMPONENTS:continue
        item={'component':row['component'],'state':row['state'] if row.get('state') in STATE_CODES else 'UNVERIFIED'}
        for key in ('installed','running'):
            value=row.get(key,'')
            if isinstance(value,str) and (re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+|[a-f0-9]{12}|hub-fw-[0-9]+\.[0-9]+\.[0-9]+',value) or value in ('unknown','NOT_INSTALLED','UNVERIFIED')):item[key]=value
        if row.get('code') in CODES:item['code']=row['code']
        item.update(safe_event({key:row.get(key) for key in ('error_type','cause_type','error_site','errno','status','ms','exit_code')}))
        for key in ('installed_ref','running_ref'):
            value=row.get(key)
            if isinstance(value,str) and re.fullmatch('[a-f0-9]{40}|development|unknown',value):item[key]=value
        clean.append(item)
    destination=Path(destination)
    fd,staged=tempfile.mkstemp(dir=destination.parent,prefix='.diagnostic-',suffix='.zip');os.close(fd)
    try:
        with zipfile.ZipFile(staged, 'w', compression=zipfile.ZIP_DEFLATED) as out:
            out.writestr('status.json', json.dumps({'schema': 1, 'created': time.time(), 'components': clean}, indent=2))
            out.writestr('events.jsonl', ''.join(json.dumps(r) + '\n' for r in sorted(rows, key=lambda x: x.get('time', 0))[-3000:]))
            out.writestr('README.txt', 'Local diagnostic snapshot. No credentials, raw logs, network addresses, datasets, weights or run outputs are included.\nStates are observations, not proof of future availability. request_id correlates gateway and inference requests.\n')
        os.replace(staged,destination)
    finally:
        if os.path.exists(staged):os.unlink(staged)
    return Path(destination)
