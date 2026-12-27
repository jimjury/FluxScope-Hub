"""Reviewed, restart-aware source + service + mirror update. Never flashes a device."""
import json
from pathlib import Path
import re
import secrets
import time

import common as C
import service_identity as I
import ota_mirror


def plan(root, revision, snapshot):
    root=Path(root).resolve()
    if not re.fullmatch('[a-f0-9]{40}',str(revision)):
        raise ValueError('请先检测正式源码版本')
    rows={r['component']:r for r in snapshot.get('components',[])}
    for key in ('resource','inference'):
        row=rows.get(key,{})
        if row.get('state') in ('WRONG_PROJECT','WRONG_SERVICE','INVALID_HEALTH') or row.get('listening') and not row.get('owned_process'):
            raise ValueError('端口或进程归属未确认，请先核验服务状态')
    return {'format':'fluxscope.update-plan.v1','id':secrets.token_hex(16),'revision':revision,
            'previous_revision':I.revision(root),'source_change':I.revision(root)!=revision or I.source_integrity(root)!='VERIFIED',
            'steps':['检查任务占用','预约服务维护','停止本项目服务','更新源码并保留备份','启动并核验实际代码','同步并核验正式固件镜像'],
            'device_update':'manual','created_at':time.time()}


def assert_idle(root):
    """Read only loopback APIs; no credentials, URLs or tasks are changed here."""
    from urllib.request import build_opener,ProxyHandler,Request,HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=build_opener(ProxyHandler({}),NoRedirect())
    base=C.local_url(root,True)
    def get(path):
        with opener.open(Request(base+path),timeout=5) as response:
            raw=response.read(4*1024**2+1)
        if len(raw)>4*1024**2:raise ValueError('更新前任务检查响应过大')
        return json.loads(raw)
    # A worker can outlive a stopped legacy API process. Port/history snapshots
    # cannot establish that replacing its Python modules is safe.
    from app.run_lock import held
    compute_lock=Path(root)/'runtime/runs/.compute.lock'
    if compute_lock.is_file() and held(compute_lock):
        raise ValueError('存在正在执行的推理任务，请先结束任务')
    if not C.services_open(root):return
    if C.probe(base+'/health',timeout=2).get('status')!=200:
        # A resource-only installation has no executor to interrupt.
        if C.project_service_running(root,'runtime/main.py'):raise ValueError('推理服务尚未就绪，请先核验后重试')
        return
    capabilities=get('/api/bootstrap').get('capabilities',{})
    if capabilities.get('maintenance'):
        if not get('/api/maintenance')['idle']:raise ValueError('存在未结束的推理或采集任务，请先停止或暂停调度')
        return
    for row in get('/api/history'):
        if row.get('status') in ('queued','loading','running','paused'):
            raise ValueError('存在未结束的推理任务，请先结束任务')
    capabilities=get('/api/bootstrap').get('capabilities',{})
    if capabilities.get('projects'):
        for project in get('/api/projects')['projects']:
            after=0
            while True:
                page=get('/api/projects/'+project['id']+'/batches?after='+str(after))
                if any(b['state'] in ('scheduled','waiting','running') for b in page):
                    raise ValueError('存在后台批量任务，请先暂停或取消调度')
                if len(page)<50:break
                after+=50
    if capabilities.get('instruments') and any(s['active'] for s in get('/api/instruments/status')['sessions']):
        raise ValueError('存在仪器采集，请先停止并保存')


def reserve(root):
    from urllib.request import build_opener,ProxyHandler,Request,HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    if not C.services_open(root):return lambda:None
    base=C.local_url(root,True);opener=build_opener(ProxyHandler({}),NoRedirect())
    def request(path,body=None,token=None):
        raw=None if body is None else json.dumps(body).encode()
        with opener.open(Request(base+path,data=raw,headers={'Content-Type':'application/json',**({'X-Flux-Token':token} if token else {})}),timeout=5) as f:return json.load(f)
    if C.probe(base+'/health',timeout=2).get('status')!=200:return lambda:None
    bootstrap=request('/api/bootstrap')
    if not bootstrap.get('capabilities',{}).get('maintenance'):return lambda:None
    token=bootstrap['token'];nonce=request('/api/maintenance',{'action':'acquire'},token)['nonce']
    def release():
        try:request('/api/maintenance',{'action':'release','nonce':nonce},token)
        except OSError:pass # The reserved old process normally has already stopped.
    return release


class Workflow:
    def __init__(self,root,revision,*,stop,start,reader,note=lambda text:None,clock=time.monotonic,sleep=time.sleep,install=C.update,inspect=ota_mirror.inspect_local,sync=ota_mirror.sync):
        self.root,self.revision=Path(root).resolve(),revision
        self.stop,self.start,self.reader,self.note=stop,start,reader,note
        self.clock,self.sleep,self.install,self.inspect,self.sync=clock,sleep,install,inspect,sync
        self.report={'format':'fluxscope.update-report.v1','revision':revision,'state':'running','steps':[],'device_update':'manual'}

    def persist(self):
        C.atom(self.root/'private/update-workflow.json',json.dumps(self.report,ensure_ascii=False,sort_keys=True).encode())

    def step(self,name,fn):
        self.report['stage']=name;self.persist();self.note(name)
        value=fn();self.report['steps'].append({'stage':name,'state':'verified','time':time.time()});self.persist();return value

    def verify_services(self):
        deadline=self.clock()+120
        while True:
            results={role:C.probe(C.local_url(self.root,role=='inference')+'/health',timeout=2) for role in ('resource','inference')}
            states={role:I.compare(self.root,role,response) for role,response in results.items()}
            if all(value=='CURRENT' for value in states.values()):
                identities={role:response['body']['identity'] for role,response in results.items()}
                if any(v.get('revision')!=self.revision for v in identities.values()):raise ValueError('实际服务提交与所选源码版本不符')
                self.report['services']={role:{k:v[k] for k in ('revision','source_sha256','instance')} for role,v in identities.items()}
                return identities
            if any(v in ('WRONG_PROJECT','WRONG_SERVICE','RESTART_REQUIRED','INVALID_HEALTH') for v in states.values()):
                raise ValueError('实际运行代码未通过核验：'+', '.join(role+' '+value for role,value in states.items()))
            if self.clock()>=deadline:raise TimeoutError('服务启动核验超时；保留当前源码和备份，可明确重试')
            self.sleep(.5)

    def source(self):
        if I.revision(self.root)!=self.revision or I.source_integrity(self.root)!='VERIFIED':
            backup,count=self.install(self.root,self.revision)
            self.report['backup_name']=Path(backup).name;self.report['source_files']=count
        if I.revision(self.root)!=self.revision or I.source_integrity(self.root)!='VERIFIED':raise ValueError('源码更新校验失败')
        contract=C.read_json(self.root/'desktop/compatibility.json',{})
        if contract and (contract.get('format')!='fluxscope.compatibility.v1' or contract.get('projects_api',1)!=1):raise ValueError('组件协议版本不兼容，请先更新管理器')

    def run(self):
        release=lambda:None
        try:
            if not re.fullmatch('[a-f0-9]{40}',str(self.revision)):raise ValueError('正式源码版本无效')
            self.step('检查任务占用',lambda:assert_idle(self.root))
            release=self.step('预约服务维护',lambda:reserve(self.root))
            self.step('停止本项目服务',self.stop)
            self.step('更新源码并保留备份',self.source)
            self.step('启动本项目服务',self.start)
            self.step('核验实际代码',self.verify_services)
            tag=self.step('同步正式固件镜像',lambda:self.sync(self.root/'private/ota-mirror',self.reader))
            actual=self.step('核验镜像完整性',lambda:self.inspect(self.root/'private/ota-mirror'))
            if tag!=actual:raise ValueError('镜像核验版本与同步结果不同')
            self.report.update(state='complete',mirror=actual,stage='等待设备手动更新',completed_at=time.time());self.persist()
            return dict(self.report)
        except Exception as error:
            self.report.update(state='failed',error_type=type(error).__name__,failed_at=time.time());self.persist();raise
        finally:release()
