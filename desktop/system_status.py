"""Bounded status checks, called off the Tk thread. No service mutation."""
import json
from pathlib import Path
import time
import common as C
import component_status as D
import releases as R
import diagnostics
import control_state as P
import service_identity as I

LABELS={'manager':'管理器','pc':'电脑专业版','flasher':'烧录工具','resource':'资源服务','inference':'推理服务','source':'服务源码','funnel':'Funnel','ota':'OTA 镜像','esp32':'ESP32 固件'}
STATES={'CURRENT':'正在运行当前代码','RESTART_REQUIRED':'文件已更新，需重启服务','LEGACY_UNVERIFIED':'旧服务未上报版本',
        'WRONG_PROJECT':'端口指向其他项目','WRONG_SERVICE':'端口为其他服务','INVALID_HEALTH':'健康响应无效','UNREACHABLE':'未连接',
        'NOT_INSTALLED':'未发现安装文件','UNVERIFIED':'版本未核验','NOT_RUNNING':'未检测到运行','RUNNING':'运行中',
        'REOPEN_REQUIRED':'文件已更新，需重开软件','VERIFIED':'已核验','NO_RECEIPT':'尚无更新校验记录','MODIFIED':'源码有本地修改',
        'INVALID_RECEIPT':'源码校验记录无效','NOT_CHECKED':'尚未检查','COMPLETE':'文件与签名完整','MISSING':'镜像不可用',
        'ENABLED':'映射已开启（公网尚未核验）','INVALID_ENDPOINT':'设备地址无效','CONNECTED':'公网连通且身份一致','DISABLED':'未开启','FAILED':'检查失败'}


def version(value):
    import re
    return value[:12] if re.fullmatch('[a-f0-9]{40}',str(value)) else 'unknown'


def _collect(root,public=False):
    root=Path(root);rows=[];health={}
    for role,name in D.NAMES.items():
        image=root/name
        if not image.is_file():image=D.known_image(role) or image
        installed,revision=D.installed(image)
        active=D.running(role)
        if role=='manager' and D.CURRENT and D.CURRENT.get('component')=='manager':
            active=[D.CURRENT]
            if getattr(__import__('sys'),'frozen',False):installed,revision=D.installed(__import__('sys').executable)
        if active and active[0].get('frozen'):
            installed,revision=D.installed(active[0]['executable'])
        if role=='manager' and not getattr(__import__('sys'),'frozen',False):installed,revision=R.VERSION,R.COMMIT
        run=', '.join(dict.fromkeys(x['version'] for x in active)) or 'unknown'
        state='NOT_INSTALLED' if installed=='NOT_INSTALLED' and not active else 'NOT_RUNNING' if not active else 'RUNNING'
        if installed=='UNVERIFIED' and not active:state='UNVERIFIED'
        if active and revision and any(x['revision']!=revision for x in active):state='REOPEN_REQUIRED'
        for entry in active:
            if entry.get('frozen'):
                try:
                    if R.sha(entry['executable'])!=entry['image_sha256']:state='REOPEN_REQUIRED'
                except OSError:state='UNVERIFIED'
        rows.append(dict(component=role,installed=installed,running=run,state=state,installed_ref=revision,running_ref=', '.join(dict.fromkeys(x['revision'] for x in active))))
    rev=I.revision(root)
    rows.append(dict(component='source',installed=version(rev),running='unknown',state=I.source_integrity(root)))
    for role,inference in (('resource',False),('inference',True)):
        result=C.probe(C.local_url(root,inference)+'/health',timeout=2)
        health[role]=result
        state=I.compare(root,role,result)
        body=result.get('body',{});identity=body.get('identity',{}) if isinstance(body,dict) else {}
        rows.append(dict(component=role,installed=version(rev),running=version(identity.get('revision')),state=state,installed_ref=rev,running_ref=identity.get('revision','unknown'),code='HEALTH_UNREACHABLE' if result.get('status')!=200 else 'OK',status=result.get('status',0),ms=result.get('ms',0),**diagnostics.safe_event({k:result.get(k) for k in ('error_type','cause_type','error_site','errno')})))
    for row in rows:
        if row['component'] in ('resource','inference') and row['state']=='UNREACHABLE':
            inference=row['component']=='inference';cfg=C.network(root)
            row['listening']=C.port_open(cfg['inference_port' if inference else 'resource_port'])
            row['owned_process']=C.project_service_running(root,'runtime/main.py' if inference else 'tools/share_vm.py')
    # A complete OTA result is a full local verification, not a cached green label.
    ota_state='MISSING';tag='unknown';ota_code='NOT_CHECKED'
    try:
        import ota_mirror
        tag=ota_mirror.inspect_local(root/'private/ota-mirror')
        ota_state='COMPLETE';ota_code='OK'
    except Exception as error:
        candidate=str(error) if isinstance(error,ValueError) else 'OTA_FILE_UNREADABLE' if isinstance(error,OSError) else 'OTA_SIGNATURE_INVALID' if type(error).__name__=='InvalidSignature' else 'OTA_VERIFY_FAILED'
        ota_code=candidate if candidate in diagnostics.CODES else 'OTA_VERIFY_FAILED'
    rows.append(dict(component='ota',installed=tag,running='unknown',state=ota_state,code=ota_code))
    funnel={'component':'funnel','installed':'unknown','running':'unknown','state':'NOT_CHECKED','checked':time.time(),'code':'NOT_CHECKED'}
    if public:
        phase_code='FUNNEL_DISCOVERY_FAILED'
        try:
            exe,url=C.tailscale(root)
            phase_code='FUNNEL_STATUS_FAILED'
            code,out=C.command(exe,['funnel','status','--json'],root,10)
            funnel['exit_code']=code
            if code:raise ValueError('FUNNEL_STATUS')
            phase_code='FUNNEL_CONFIG_CONFLICT'
            config=json.loads(out or '{}');host=C.own_funnel(config,root)
            if not host or not config.get('AllowFunnel',{}).get(host):funnel.update(state='DISABLED',code='OK')
            else:
                remote=C.probe(url+'/health',timeout=8)
                funnel.update(status=remote.get('status',0),ms=remote.get('ms',0))
                expected=health['resource'].get('body',{}).get('identity',{}).get('instance')
                actual=remote.get('body',{}).get('identity',{}).get('instance')
                funnel['state']='CONNECTED' if expected and actual==expected and I.compare(root,'resource',remote)=='CURRENT' else 'FAILED'
                funnel['code']='OK' if funnel['state']=='CONNECTED' else 'FUNNEL_PUBLIC_UNREACHABLE' if remote.get('status')!=200 else 'FUNNEL_INSTANCE_MISMATCH'
        except Exception as error:funnel.update(state='FAILED',code=phase_code,**diagnostics.exception_fields(error))
        diagnostics.emit(root,{'component':'manager','revision':R.COMMIT,'version':R.VERSION},'network',funnel['code'],error_type=funnel.get('error_type',''))
    else:
        try:
            exe=C.tailscale_executable()
            if not exe:funnel.update(state='DISABLED',code='OK')
            else:
                code,out=C.command(exe,['funnel','status','--json'],root,4)
                if code:raise RuntimeError('无法读取本机映射')
                config=json.loads(out or '{}');host=C.own_funnel(config,root)
                funnel.update(state='ENABLED' if host and config.get('AllowFunnel',{}).get(host) else 'DISABLED',code='OK')
        except Exception as error:funnel.update(state='FAILED',code='FUNNEL_STATUS_FAILED',**diagnostics.exception_fields(error))
    rows.append(funnel)
    # The existing default USB endpoint only; never sweep LAN hosts or change a device.
    target=C.read_json(root/'private/manager-settings.json',{}).get('device_url','http://192.168.10.1')
    invalid_target=False
    try:target=P.device_origin(target);device=C.probe(target+'/api/device/status',timeout=2)
    except ValueError:target='';device={'status':0};invalid_target=True
    body=device.get('body',{});firmware='unknown';device_state='UNREACHABLE'
    if device.get('status')==200 and isinstance(body,dict) and isinstance(body.get('protocol'),str) and body['protocol'].startswith('hub-'):
        import re
        candidate=body.get('version',body.get('firmware_version',''))
        if isinstance(candidate,str) and re.fullmatch(r'v?[0-9]+\.[0-9]+\.[0-9]+',candidate):firmware=candidate.lstrip('v');device_state='RUNNING'
        else:device_state='UNVERIFIED'
    rows.append(dict(component='esp32',installed=firmware,running=firmware,state='INVALID_ENDPOINT' if invalid_target else device_state,target=target))
    return {'schema':1,'checked':time.time(),'components':rows,'ota_code':ota_code,'public_checked':public}


def collect(root,public=False):
    try:return _collect(root,public)
    except Exception as error:
        fields=diagnostics.exception_fields(error)
        diagnostics.emit(root,{'component':'manager','revision':R.COMMIT,'version':R.VERSION},'operation','STATUS_CHECK_FAILED',**fields)
        rows=[dict(component=component,installed='unknown',running='unknown',state='FAILED',code='STATUS_CHECK_FAILED',**fields) for component in LABELS]
        return {'schema':1,'checked':time.time(),'components':rows,'check_failed':True}


def export(root,destination,snapshot):
    return diagnostics.export_bundle(root,destination,snapshot,additional_roots=(D.registry().parent,))
