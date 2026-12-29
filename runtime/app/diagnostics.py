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
CODES.update({'JOB_OWNER_DENIED','COMPUTE_MANAGED_REQUIRED'})
STATE_CODES={'CURRENT','RESTART_REQUIRED','LEGACY_UNVERIFIED','WRONG_PROJECT','WRONG_SERVICE','INVALID_HEALTH','UNREACHABLE','NOT_INSTALLED','UNVERIFIED','NOT_RUNNING','RUNNING','REOPEN_REQUIRED','VERIFIED','NO_RECEIPT','MODIFIED','INVALID_RECEIPT','NOT_CHECKED','COMPLETE','MISSING','CONNECTED','DISABLED','FAILED'}
# INT32 project/capture diagnostics
CODES.update({
    'COMPUTE_AUTH',
    'COMPUTE_DISABLED',
    'INSTRUMENT_ADDRESS',
    'INSTRUMENT_CALIBRATION_INVALID',
    'INSTRUMENT_CALIBRATION_OVERFLOW',
    'INSTRUMENT_CONNECTION_INVALID',
    'INSTRUMENT_CREDENTIALS_REQUIRE_TLS',
    'INSTRUMENT_CREDENTIAL_INVALID',
    'INSTRUMENT_CURSOR_INVALID',
    'INSTRUMENT_DISCONNECTED',
    'INSTRUMENT_FIELDS',
    'INSTRUMENT_FIELD_DUPLICATE',
    'INSTRUMENT_FIELD_UNSUPPORTED',
    'INSTRUMENT_FORMAT',
    'INSTRUMENT_FRAME_LIMIT',
    'INSTRUMENT_MODBUS_HEADER',
    'INSTRUMENT_MODBUS_RESPONSE',
    'INSTRUMENT_MQTT_CONNECT',
    'INSTRUMENT_MQTT_HEADER',
    'INSTRUMENT_MQTT_KEEPALIVE',
    'INSTRUMENT_MQTT_PACKET_LIMIT',
    'INSTRUMENT_MQTT_PARTIAL_TIMEOUT',
    'INSTRUMENT_MQTT_PUBLISH',
    'INSTRUMENT_MQTT_SUBSCRIBE',
    'INSTRUMENT_MQTT_TEXT',
    'INSTRUMENT_MQTT_TOPIC',
    'INSTRUMENT_MQTT_UNEXPECTED_TOPIC',
    'INSTRUMENT_MQTT_USERNAME_REQUIRED',
    'INSTRUMENT_NOT_CONNECTED',
    'INSTRUMENT_OBSERVER_EXPIRED',
    'INSTRUMENT_PORT',
    'INSTRUMENT_PROFILE_FIELD_UNSUPPORTED',
    'INSTRUMENT_PROTOCOL',
    'INSTRUMENT_RANGE',
    'INSTRUMENT_READ_REGISTER',
    'INSTRUMENT_RETAINED_POLICY',
    'INSTRUMENT_REVISION',
    'INSTRUMENT_SAMPLE_GAP',
    'INSTRUMENT_SAMPLE_INVALID',
    'INSTRUMENT_SEQUENCE',
    'INSTRUMENT_SESSION_CONFLICT',
    'INSTRUMENT_SESSION_EXPIRED',
    'INSTRUMENT_SOURCE_BUSY',
    'INSTRUMENT_SOURCE_INTERRUPTED',
    'INSTRUMENT_SOURCE_STARTED',
    'INSTRUMENT_SOURCE_STOPPED',
    'INSTRUMENT_TLS_INVALID',
    'INSTRUMENT_TOPIC',
    'INSTRUMENT_UNIT',
    'INSTRUMENT_UNIT_ID',
    'INSTRUMENT_USE_PAIRED_IP',
    'JOB_ACTION',
    'JOB_ALREADY_STARTED',
    'JOB_BODY',
    'JOB_BUILTIN_ONLY',
    'JOB_CATALOG_CHANGED',
    'JOB_CONTEXT_CHANGED',
    'JOB_CONTEXT_OFFSET',
    'JOB_CONTEXT_RESOURCE',
    'JOB_CONTEXT_UNAVAILABLE',
    'JOB_DIMENSION_LIMIT',
    'JOB_EXPERIMENT_SELECTION',
    'JOB_FEATURES',
    'JOB_FILE',
    'JOB_HISTORY_OFFSET',
    'JOB_ID',
    'JOB_INTENT_CHANGED',
    'JOB_LOCAL_OFFLINE',
    'JOB_LOCAL_ONLY',
    'JOB_LOCAL_REJECTED',
    'JOB_LOCAL_SIZE',
    'JOB_MODEL_WEIGHT',
    'JOB_NOT_FINISHED',
    'JOB_RATE',
    'JOB_REGISTERED_EXPERIMENT_REQUIRED',
    'JOB_RESOURCE',
    'JOB_RESULT',
    'JOB_RESULT_CHANGED',
    'JOB_RESULT_INTEGRITY',
    'JOB_RESULT_LIMIT',
    'JOB_RESULT_OFFSET',
    'JOB_RESULT_PAGE_SIZE',
    'JOB_RUN_ID',
    'JOB_SAMPLE_STRIDE',
    'JOB_UNKNOWN',
    'JOB_UPLOAD_CHANGED',
    'JOB_UPLOAD_CHUNK',
    'JOB_UPLOAD_DATA',
    'JOB_UPLOAD_OFFSET',
    'JOB_UPLOAD_PATH',
    'JOB_UPLOAD_QUOTA',
    'JOB_UPLOAD_SIZE',
    'JOB_USE_NORMALIZED',
    'PROJECT_ADAPTER_NOT_PORTABLE',
    'PROJECT_ADMISSION_ACTION',
    'PROJECT_ADMISSION_INVALID',
    'PROJECT_ADMISSION_POLICY',
    'PROJECT_ALIAS_CHANGED',
    'PROJECT_ALIAS_INVALID',
    'PROJECT_ALIAS_MODEL_CHANGED',
    'PROJECT_ALIAS_NOT_VERIFIED',
    'PROJECT_ANALYSIS_INVALID',
    'PROJECT_ANALYSIS_LIMIT',
    'PROJECT_ANALYSIS_UNSUPPORTED',
    'PROJECT_API_SCOPE',
    'PROJECT_ASSET_CHANGED',
    'PROJECT_ASSET_IDENTITY',
    'PROJECT_ASSET_INTEGRITY',
    'PROJECT_ASSET_INVALID',
    'PROJECT_ASSET_LIMIT',
    'PROJECT_ASSET_MISSING',
    'PROJECT_ASSET_SIZE',
    'PROJECT_AUTH_REQUIRED',
    'PROJECT_BATCH_ACTION',
    'PROJECT_BATCH_CAPACITY',
    'PROJECT_BATCH_HISTORY_LIMIT',
    'SERVICE_MAINTENANCE_RESERVED',
    'SERVICE_MAINTENANCE_CHANGED',
    'SERVICE_TASKS_ACTIVE',
    'PROJECT_BATCH_ITEM_INVALID',
    'PROJECT_BATCH_LIMIT',
    'PROJECT_BATCH_NOT_FOUND',
    'PROJECT_BATCH_POLICY',
    'PROJECT_BATCH_STATE',
    'PROJECT_BODY_INVALID',
    'PROJECT_CHUNKS_INVALID',
    'PROJECT_CHUNK_INTEGRITY',
    'PROJECT_CONFIGURATION_LIMIT',
    'PROJECT_CONTROL_BUSY',
    'PROJECT_CONTROL_EXPIRED',
    'PROJECT_COUNT_LIMIT',
    'PROJECT_COVERAGE_LIMIT',
    'PROJECT_CURSOR_INVALID',
    'PROJECT_DATABASE_VERSION_UNSUPPORTED',
    'PROJECT_DEPENDENCY_NOT_FOUND',
    'PROJECT_DEPTH_LIMIT',
    'PROJECT_DOCUMENT_FIELD_UNSUPPORTED',
    'PROJECT_DOCUMENT_INVALID',
    'PROJECT_DOCUMENT_LIMIT',
    'PROJECT_DOCUMENT_NOT_FOUND',
    'PROJECT_FORBIDDEN',
    'PROJECT_FORMAT_UNSUPPORTED',
    'PROJECT_HEALTH_FLAT_RUN',
    'PROJECT_HEALTH_INVALID',
    'PROJECT_HEALTH_RANGE',
    'PROJECT_ID_INVALID',
    'PROJECT_IMPORTED_NATIVE_LOCAL_ONLY',
    'PROJECT_IMPORT_FILE_CONFLICT',
    'PROJECT_IMPORT_ID_CONFLICT',
    'PROJECT_IMPORT_PATH',
    'PROJECT_IMPORT_PREVIEW_CHANGED',
    'PROJECT_INSTRUMENT_CONFIGURATION_LOCAL_ONLY',
    'PROJECT_JSON_INVALID',
    'PROJECT_JSON_LIMIT',
    'PROJECT_LABEL_INVALID',
    'PROJECT_LABEL_RANGE',
    'PROJECT_LABEL_SCOPE',
    'PROJECT_LABEL_SOURCE_CHANGED',
    'PROJECT_LABEL_SOURCE_FORMAT',
    'PROJECT_LABEL_TRUTH',
    'PROJECT_LEASE_ACTION',
    'PROJECT_MEMBER_LIMIT',
    'PROJECT_MEMBER_NOT_FOUND',
    'PROJECT_MODELS_INVALID',
    'PROJECT_MODEL_DECLARATION_CHANGED',
    'PROJECT_MODEL_DEPENDENCY',
    'PROJECT_MODEL_DISABLED',
    'PROJECT_MODEL_INPUTS',
    'PROJECT_MODEL_INVALID',
    'PROJECT_MODEL_NOT_VERIFIED',
    'PROJECT_NAME_INVALID',
    'PROJECT_NOT_FOUND',
    'PROJECT_NUMBER_INVALID',
    'PROJECT_PACKAGE_INVALID',
    'PROJECT_PACKAGE_REQUIRED',
    'PROJECT_PLANS_INVALID',
    'PROJECT_PLAN_DEPENDENCY',
    'PROJECT_PRIVATE_OR_EXECUTABLE_FIELD',
    'PROJECT_RECOMMENDATION_NOT_VERIFIED',
    'PROJECT_RECORD_LIMIT',
    'PROJECT_RECOVER_ORIGINAL_RUN_FIRST',
    'PROJECT_REFERENCE_CHECK_LIMIT',
    'PROJECT_REFERENCE_CONTEXT_CHANGED',
    'PROJECT_REFERENCE_CONTEXT_MISSING',
    'PROJECT_REFERENCE_DISTRIBUTION_INVALID',
    'PROJECT_REFERENCE_EXECUTION_REQUIRED',
    'PROJECT_REFERENCE_INVALID',
    'PROJECT_REFERENCE_RUN_MISMATCH',
    'PROJECT_REFERENCE_SAMPLE_DUPLICATE',
    'PROJECT_REFERENCE_SAMPLE_MISSING',
    'PROJECT_REFERENCE_TOLERANCE',
    'PROJECT_REJECTED',
    'PROJECT_RELAY_RESPONSE_LIMIT',
    'PROJECT_RELAY_ROUTE',
    'PROJECT_REMOTE_BUILTIN_ONLY',
    'PROJECT_REMOTE_EXECUTION_FIELD',
    'PROJECT_REQUEST_FIELD_UNSUPPORTED',
    'PROJECT_RESOURCE_CHANGED',
    'PROJECT_RESOURCE_CONFIGURATION_LOCAL_ONLY',
    'PROJECT_RESOURCE_INVALID',
    'PROJECT_RESOURCE_OUT_OF_SCOPE',
    'PROJECT_RESTORE_LOCAL_ONLY',
    'PROJECT_REVISION_CONFLICT',
    'PROJECT_ROLE_INVALID',
    'PROJECT_ROUTE_NOT_FOUND',
    'PROJECT_RUN_MODEL_MISSING',
    'PROJECT_RUN_NOT_TERMINAL',
    'PROJECT_RUN_OUT_OF_SCOPE',
    'PROJECT_SAMPLE_LIMIT',
    'PROJECT_SCALER_DEPENDENCY',
    'PROJECT_SCALER_NOT_SHARED',
    'PROJECT_SERVICE_UNAVAILABLE',
    'PROJECT_SHA_INVALID',
    'PROJECT_SIZE_LIMIT',
    'PROJECT_SUBMISSION_CONFLICT',
    'PROJECT_TEXT_LIMIT',
    'PROJECT_TIME_LENGTH',
    'PROJECT_TRANSFER_BUSY',
    'PROJECT_TRANSFER_CACHE_FULL',
    'PROJECT_TRANSFER_EXPIRED',
    'PROJECT_TRANSFER_INTEGRITY',
    'PROJECT_TRANSFER_SIZE_LIMIT',
    'PROJECT_TRANSFORM_OVERFLOW',
    'PROJECT_TRANSFORM_UNSUPPORTED',
    'PROJECT_TRANSFORM_WINDOW',
    'PROJECT_VALIDATION_PURPOSE',
    'PROJECT_VERIFICATION_REQUIRED',
    'PROJECT_ZIP_DUPLICATE_OR_LIMIT',
    'PROJECT_ZIP_ENTRY_INVALID',
    'PROJECT_ZIP_UNDECLARED_ENTRY',
})
ERROR_TYPES.add('ProjectError')
SITES.update({'project_api.py','project_store.py','project_capsule.py','project_analysis.py','durable_batch.py','instruments.py','instrument_capture.py','update_workflow.py'})
ROUTES.update({'/api/projects':'project','/api/instruments/status':'capture','/api/instruments/session':'capture','/api/instruments/samples':'capture','/api/live/session':'capture','/api/live/samples':'capture'})
PHASES.update({'project','capture'})
ACTION_PHASES={'启动服务':'startup','重启服务':'startup','同步固件镜像':'mirror','检测更新':'check_release','应用更新':'update_source','更新软件':'update_software','连接诊断':'network','检测连接':'network','开启 Funnel':'network','关闭 Funnel':'network','导入资源':'catalog','准备浏览器模型':'catalog','准备 Parquet 缓存':'catalog','检测烧录引擎':'flash'}


def route_name(path):
    path = urlsplit(path).path
    return ROUTES.get(path, 'ota' if path.startswith('/api/ota/') else
                      'blob' if path.startswith('/api/blobs/') else 'project' if path.startswith('/api/projects/') else 'capture' if path.startswith('/api/instruments/') else 'other')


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


def update_snapshot(root):
    """Whitelist only stage observations from the manager's latest update."""
    stages={'检查任务占用','预约服务维护','停止本项目服务','更新源码并保留备份','启动本项目服务','核验实际代码','同步正式固件镜像','核验镜像完整性','等待设备手动更新'}
    try:
        path=Path(root)/'private/update-workflow.json'
        if path.stat().st_size>65536:return None
        value=json.loads(path.read_text(encoding='utf-8'))
        if value.get('format')!='fluxscope.update-report.v1':return None
        result={'state':value['state'] if value.get('state') in ('running','failed','complete') else 'unknown'}
        if re.fullmatch('[a-f0-9]{40}',str(value.get('revision',''))):result['revision']=value['revision']
        if value.get('stage') in stages:result['stage']=value['stage']
        result['steps']=[{'stage':s['stage'],'state':'verified'} for s in value.get('steps',[])[:16] if isinstance(s,dict) and s.get('stage') in stages and s.get('state')=='verified']
        return result
    except (OSError,ValueError,TypeError,RecursionError):return None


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
            out.writestr('status.json', json.dumps({'schema': 1, 'created': time.time(), 'components': clean, 'maintenance':update_snapshot(root)}, indent=2))
            out.writestr('events.jsonl', ''.join(json.dumps(r) + '\n' for r in sorted(rows, key=lambda x: x.get('time', 0))[-3000:]))
            out.writestr('README.txt', 'Local diagnostic snapshot. No credentials, raw logs, network addresses, datasets, weights or run outputs are included.\nStates are observations, not proof of future availability. request_id correlates gateway and inference requests.\n')
        os.replace(staged,destination)
    finally:
        if os.path.exists(staged):os.unlink(staged)
    return Path(destination)
