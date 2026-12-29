"""Authenticated resources and opt-in constrained jobs via Funnel; no general admin API."""
import argparse, hashlib, json, os, re, secrets, shutil, sys, tempfile, threading, time, gzip, stat, marshal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from remote_compute import RemoteCompute, JobError
from browser_assets import lookup as browser_lookup
import sqlite3
import ota_mirror
import service_identity
from access_registry import Registry, AccessError
from access_gateway import GatewayAccess, attach as attach_access
import diagnostics
from resource_catalog import summaries, chunks, bounded_snapshot
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'cloud'))
from catalog_store import ROLES,FIELDS,signature,digest,sanitized,canonical,MAX_FILE
RUNTIME=ROOT/'runtime'
TOKEN_PATH=ROOT/'private'/'read-token.txt'

def file_digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def atomic_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.status-')
    try:
        with os.fdopen(fd,'wb') as out:out.write(canonical(obj))
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def parquet_variant(runtime,row,original,detail=None,prepare=False):
    """Prefer exact Snappy Parquet, report every fallback; do not alter source."""
    detail={} if detail is None else detail
    if not original['name'].lower().endswith('.csv'):
        detail['reason']='already_'+Path(original['name']).suffix.lstrip('.');return None
    root=runtime/'library'/'hub_parquet';root.mkdir(parents=True,exist_ok=True)
    options=row.get('format') or {}
    key=digest({'source':original['sha256'],'format':options,'revision':3})
    dest=root/(key+'.v3.parquet');meta=dest.with_suffix('.json')
    src=(runtime/row['path']).resolve()
    if dest.is_file() and meta.is_file():
        try:
            m=json.loads(meta.read_text(encoding='utf-8'))
            if m.get('source')==original['sha256'] and m['sha256']==file_digest(dest):
                detail.update(reason='verified_cache',parquet_bytes=dest.stat().st_size)
                return dest
        except (OSError,ValueError,KeyError):pass
    if not prepare:
        detail['reason']='CACHE_NOT_PREPARED';return None
    try:
        import pandas as pd
        import pyarrow
        pyarrow.set_cpu_count(1);pyarrow.set_io_thread_count(1)
    except ImportError:
        detail['reason']='PARQUET_DEPENDENCY';return None
    tmp=None
    try:
        # Same parser options as the professional runtime.
        encoding=options.get('encoding') or 'utf-8-sig'
        try:frame=pd.read_csv(src,sep=options.get('delimiter') or None,engine='python',encoding=encoding)
        except UnicodeDecodeError:
            if options.get('encoding'):raise
            frame=pd.read_csv(src,sep=options.get('delimiter') or None,engine='python',encoding='gb18030')
        frame.columns=[str(x).strip() for x in frame.columns]
        if not isinstance(frame.index,pd.RangeIndex) or (row.get('rows') is not None and len(frame)!=int(row['rows'])):raise ValueError('ROW_COUNT')
        if len(set(frame.columns))!=len(frame.columns):raise ValueError('DUPLICATE_COLUMNS')
        fd,tmp=tempfile.mkstemp(dir=root,suffix='.parquet');os.close(fd)
        frame.to_parquet(tmp,engine='pyarrow',compression='snappy',index=False)
        restored=pd.read_parquet(tmp,engine='pyarrow')
        pd.testing.assert_frame_equal(frame,restored,check_exact=True)
        os.replace(tmp,dest)
        atomic_json(meta,{'source':original['sha256'],'sha256':file_digest(dest),'original_bytes':src.stat().st_size,'parquet_bytes':dest.stat().st_size})
        detail.update(reason='converted',parquet_bytes=dest.stat().st_size)
        return dest
    except Exception as e:
        detail['reason']='PARQUET_CONVERSION_'+type(e).__name__
        print('HUB_PARQUET:',row.get('id','dataset'),detail['reason'],flush=True);return None
    finally:
        if tmp and os.path.exists(tmp):os.unlink(tmp)

def index(runtime):
    runtime=Path(runtime).resolve();lib=(runtime/'library').resolve()
    raw=json.loads((runtime/'config/catalog.json').read_text(encoding='utf-8-sig'))
    local_models={m['id']:m for m in raw.get('models',[])}
    result={k:[] for k in ROLES.values()};blobs={};models={};memo={};report=[]
    def asset(rel,expected=None):
        p=(runtime/rel).resolve()
        if lib not in p.parents or not p.is_file() or p.stat().st_size>MAX_FILE:raise ValueError('Invalid registered library file: '+str(rel))
        if p not in memo:memo[p]={'sha256':file_digest(p),'size':p.stat().st_size,'name':p.name}
        f=memo[p]
        if expected and f['sha256']!=expected:raise ValueError('Registered weight hash mismatch')
        blobs[f['sha256']]=(p,f['size'],p.stat().st_mtime_ns);return f
    for role,group in ROLES.items():
        for old in raw.get(group,[]):
            # Do not re-share transient mixtures or downloaded resources by default.
            if old.get('hub_origin')=='cloud' or old.get('hub_sources'):continue
            if role=='weight' and old['model_id'] not in models:continue
            row=sanitized(old);row['files']={}
            for k in FIELDS[role]:
                if row.get(k):row['files'][k]=asset(row[k],row.get('sha256') if role=='weight' and k=='path' else None)
                row.pop(k,None)
            if role=='model':row['signature']=signature(row);models[old['id']]=row
            if role=='weight':row['model_signature']=models[old['model_id']]['signature']
            row['original_id']=old['id'];row['id']=digest(row);row['version']=row['id'][:12]
            if role=='weight' and 'path' in row['files']:
                original=row['files']['path']
                variant,reason=browser_lookup(runtime,local_models[old['model_id']],old,original['sha256'])
                row['browser_status']=reason
                if variant:
                    # Keep native path and its ID untouched for remote compute and hybrid inference.
                    row['files']['browser_model']={**asset(str(variant.relative_to(runtime))),'name':original['name'] if original['name'].lower().endswith('.flux.json') else Path(original['name']).stem+'.flux.json'}
            if role=='data' and 'path' in row['files']:
                detail={};variant=parquet_variant(runtime,old,row['files']['path'],detail);row['transport_reason']=detail.get('reason','unknown')
                if variant:
                    row['files']['parquet']={**asset(str(variant.relative_to(runtime))),'name':Path(row['files']['path']['name']).stem+'.parquet'}
                report.append({'id':old['id'],'name':row.get('name',''),'original_bytes':row['files']['path']['size'],'preferred_bytes':row['files'].get('parquet',row['files']['path'])['size'],'format':'parquet' if variant else Path(row['files']['path']['name']).suffix.lstrip('.'),'reason':row['transport_reason']})
                if len(report)%10==0:print('HUB_INDEX: datasets prepared',len(report),flush=True)
            result[group].append(row)
    atomic_json(runtime/'library'/'hub_parquet'/'report.json',{'datasets':report,'total':len(report),'preferred_parquet':sum(r['format']=='parquet' for r in report),'original_bytes':sum(r['original_bytes'] for r in report),'preferred_bytes':sum(r['preferred_bytes'] for r in report)})
    return result,blobs

def load_token(path=TOKEN_PATH):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        try:
            with path.open('x',encoding='ascii') as f:f.write(secrets.token_urlsafe(32))
            if os.name!='nt':path.chmod(0o600)
        except FileExistsError:pass
    token=path.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',token):raise ValueError('Invalid private read token')
    return token

class MirrorUnavailable(Exception):
    def __init__(self,code,file='',cause=None):
        super().__init__(code);self.code=code;self.file=file
        self.detail={'code':code,'file':file}
        if cause is not None:self.detail.update(error_type=type(cause).__name__,errno=getattr(cause,'errno',None),winerror=getattr(cause,'winerror',None))

class OTAGateway:
    """One server-owned mirror root; no discovery result before complete payloads.

    Payload hashes and signature presence are checked here. Cryptographic trust
    remains with the verified synchronizer and the device's signature verifier.
    No downloading, rewriting, remounting or automatic service restart occurs.
    """
    contract=2
    def __init__(self,root):self.root=Path(os.path.abspath(root))
    def read_file(self,tag,name):
        p=self.root/tag/name if tag else self.root/name
        limit=ota_mirror.FILES[name] if tag else 63
        try:
            resolved_root=self.root.resolve()
            if p.is_symlink() or (tag and (p.parent.is_symlink() or getattr(p.parent,'is_junction',lambda:False)())) or not p.resolve().is_relative_to(resolved_root):raise MirrorUnavailable('OTA_PATH_UNSAFE',name)
            with p.open('rb') as stream:
                before=os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=limit:raise MirrorUnavailable('OTA_FILE_SIZE',name)
                data=stream.read(limit+1);after=os.fstat(stream.fileno())
            if len(data)!=before.st_size or (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):raise MirrorUnavailable('OTA_FILE_CHANGED',name)
            return data
        except MirrorUnavailable:raise
        except OSError as error:raise MirrorUnavailable('OTA_FILE_UNREADABLE',name,error) from error
    def current_tag(self):
        try:
            tag=self.read_file('', 'firmware-release.txt').decode('ascii');ota_mirror.tag_version(tag);return tag
        except (ValueError,UnicodeError) as error:raise MirrorUnavailable('OTA_INDEX_INVALID','firmware-release.txt',error) from error
    def inspect(self,tag=None):
        tag=tag or self.current_tag()
        try:ota_mirror.tag_version(tag)
        except ValueError as error:raise MirrorUnavailable('OTA_INDEX_INVALID','firmware-release.txt',error) from error
        files={name:self.read_file(tag,name) for name in ota_mirror.FILES}
        try:
            m=json.loads(files['ota-manifest.json'])
            if not isinstance(m,dict) or type(m.get('schema')) is not int or m.get('schema')!=1 or m.get('tag')!=tag or m.get('version')!=tag[7:] or m.get('target')!='esp32s3' or type(m.get('flash_bytes')) is not int or m.get('flash_bytes')!=16777216 or not re.fullmatch('[a-f0-9]{40}',str(m.get('commit',''))):raise ValueError('identity')
            expected=[(m['firmware'][p],ota_mirror.ota.ASSETS[p]) for p in ('rndis','ncm')]+[(m['web'],ota_mirror.ota.ASSETS['web'])]
            for entry,name in expected:
                if entry['name']!=name or type(entry['size']) is not int or entry['size']!=len(files[name]) or entry['sha256']!=hashlib.sha256(files[name]).hexdigest():raise MirrorUnavailable('OTA_PAYLOAD_MISMATCH',name)
            sig=files['ota-manifest.sig']
            if not 8<=len(sig)<=128 or sig[0]!=0x30:raise MirrorUnavailable('OTA_SIGNATURE_FORMAT','ota-manifest.sig')
        except MirrorUnavailable:raise
        except (ValueError,KeyError,TypeError,UnicodeError,RecursionError) as error:raise MirrorUnavailable('OTA_MANIFEST_INVALID','ota-manifest.json',error) from error
        return tag,files
    def route(self,path):
        if path=='/api/ota/firmware-release.txt':
            tag,_=self.inspect();return tag.encode('ascii')
        match=re.fullmatch(r'/api/ota/(hub-fw-[0-9]+\.[0-9]+\.[0-9]+)/([A-Za-z0-9_.-]+)',path)
        if not match or match[2] not in ota_mirror.FILES:return None
        tag,name=match.groups()
        if not (self.root/tag).exists():
            if tag!=self.current_tag():return None
        _,files=self.inspect(tag);return files[name]

class ReadServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,addr,token,resource_index,metrics_path=None,runtime=None,ota_root=None,access=None):
        self.identity=service_identity.capture(ROOT,'resource');self.diagnostic_root=ROOT
        attach_access(self,access)
        self.token=token;self.catalog,self.blobs=resource_index
        self.compute=RemoteCompute(Path(runtime),self.catalog,ROOT/'private'/'compute-token.txt') if runtime is not None else None
        if self.compute:self.compute.access=access
        self.compact={};self.bulk_payload={};self.selection={}
        self.payload=canonical(self.catalog);self.payload_gzip=gzip.compress(self.payload,compresslevel=5,mtime=0)
        self.catalog_revision=hashlib.sha256(self.payload).hexdigest()
        self.catalog_summaries=summaries(self.catalog)
        self._catalog_index=None
        self.index_generation()
        self.catalog_details={(group,row['id']):row for group,rows in self.catalog.items() for row in rows}
        self.metrics_path=Path(metrics_path) if metrics_path else None;self.metrics_lock=threading.Lock();self.metrics={'pid':os.getpid(),'started':time.time(),'requests':0,'active':0,'bytes_sent':0,'errors':0,'last_status':0,'last_ms':0,'last_route':'','recent':[],'counts':{k:len(v) for k,v in self.catalog.items()}}
        self.ota=OTAGateway(ota_root if ota_root is not None else ROOT/'private'/'ota-mirror')
        self.ota_lock=threading.RLock();self.ota_last=None;self.ota_diagnostic_error=None
        super().__init__(addr,ReadHandler)
        self.publish_metrics()
        diagnostics.emit(ROOT,self.identity,'startup','LISTENING')
    def server_close(self):
        self.access_closed.set()
        if hasattr(self,"access_thread"):self.access_thread.join(timeout=2)
        super().server_close()
    def ota_state(self,error=None,validated_tag=None):
        with self.ota_lock:
            tag=''
            if error is None:
                try:
                    tag=validated_tag if validated_tag is not None else self.ota.inspect()[0]
                    state={'ready':True,'tag':tag,'code':'OK','contract':self.ota.contract}
                except MirrorUnavailable as failure:error=failure
            if error is not None:state={'ready':False,'code':error.code,'contract':self.ota.contract}
            detail=error.detail if error else {}
            identity=(state,detail)
            if identity!=self.ota_last and self.metrics_path:
                path=self.metrics_path.parent/'service-logs'/'ota-status.json'
                previous={}
                try:
                    if path.stat().st_size<=131072:previous=json.loads(path.read_text(encoding='utf-8'))
                except (OSError,ValueError,RecursionError):pass
                if not isinstance(previous,dict):previous={}
                events=previous.get('events',[])
                if not isinstance(events,list):events=[]
                modules={}
                for key,source in [('gateway',Path(__file__)),('mirror',Path(ota_mirror.__file__)),('package',Path(ota_mirror.ota.__file__))]:
                    try:modules[key]={'file':str(source.resolve()),'sha256':hashlib.sha256(source.read_bytes()).hexdigest()}
                    except OSError:modules[key]={'file':str(source)}
                stamp=time.strftime('%Y-%m-%d %H:%M:%S%z',time.localtime())
                record={'time':stamp,'pid':os.getpid(),'state':state,'detail':detail}
                loaded={name:hashlib.sha256(marshal.dumps(fn.__code__)).hexdigest() for name,fn in [('gateway',OTAGateway.route),('mirror',ota_mirror.response),('package',ota_mirror.ota.manifest)]}
                record.update(python=sys.executable,root=str(self.ota.root),modules=modules,loaded_code_sha256=loaded)
                diagnostic={'pid':os.getpid(),'python':sys.executable,'python_version':sys.version.split()[0],'root':str(self.ota.root),'modules':modules,'loaded_code_sha256':loaded,'state':state,'detail':detail,'events':(events+[record])[-20:]}
                try:atomic_json(path,diagnostic);self.ota_diagnostic_error=None
                except OSError as failure:
                    if type(failure).__name__!=self.ota_diagnostic_error:print('OTA��ϼ�¼д��ʧ�ܣ�'+type(failure).__name__,flush=True);self.ota_diagnostic_error=type(failure).__name__
                self.ota_last=identity
            self.metrics['ota']=state
            return state
    def index_generation(self):
        current=self._catalog_index
        revision=self.catalog_revision
        if current is not None and current['revision']==revision:return current
        base={'format':'fluxscope.catalog.v1','revision':revision,'total':len(self.catalog_summaries),'counts':{k:len(v) for k,v in self.catalog.items()}}
        parts=chunks(self.catalog_summaries,canonical)
        raw=bounded_snapshot(self.catalog_summaries,base,canonical)
        # Publish one coherent generation; no reader sees a half-rebuilt cache.
        current={'revision':revision,'base':base,'parts':parts,'snapshot':raw,'gzip':gzip.compress(raw,compresslevel=5,mtime=0) if raw is not None else None}
        self._catalog_index=current
        return current
    @property
    def catalog_parts(self):return self.index_generation()['parts']
    @property
    def catalog_snapshot(self):return self.index_generation()['snapshot']
    @property
    def catalog_snapshot_gzip(self):return self.index_generation()['gzip']
    def compact_group(self,group):
        if group not in self.compact:
            keys=('id','original_id','name','collection','dataset_name','temperature','condition','kind','mode','data_kind','files','version','transport_reason','browser_status','model_id','model_signature','signature','features','columns','target','target_factor','time','warmup','adapter','architecture','outputs','output_name','output_unit','output_factor','dataset','rows','task_profile','dataset_id','experiment_id','groups')
            rows=[]
            for row in self.catalog[group]:
                item={k:row[k] for k in keys if k in row}
                if group=='datasets' and 'parquet' in item.get('files',{}):item['files']={k:v for k,v in item['files'].items() if k!='path'}
                rows.append(item)
            self.compact[group]=rows
        return self.compact[group]
    def selection_group(self,group):
        if group not in self.selection:
            keys=('id','original_id','name','collection','temperature','condition','kind','model_id','model_signature','signature','features','columns','target','warmup','adapter','dataset','rows','task_profile','dataset_id','experiment_id','groups')
            self.selection[group]=[]
            for row in self.compact_group(group):
                item={k:row[k] for k in keys if k in row}
                if group=='models' and row.get('files',{}).get('plugin_path'):item['files']={'plugin_path':True}
                self.selection[group].append(item)
        return self.selection[group]
    def publish_metrics(self):
        if self.metrics_path:
            try:atomic_json(self.metrics_path,self.metrics)
            except OSError:pass

class ReadHandler(GatewayAccess,BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):pass # Do not log credentials or remote paths.
    def send_response(self,code,message=None):
        self.metric_status=code
        self.diagnostic_status=code
        super().send_response(code,message)
        if getattr(self,'request_id',None):self.send_header('X-Flux-Request-ID',self.request_id)
    def reply(self,status,data,kind='application/json',encoded=False):
        if not encoded and len(data)>1024 and 'gzip' in self.headers.get('Accept-Encoding','') and kind=='application/json':
            data=gzip.compress(data,compresslevel=5,mtime=0);encoded=True
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if encoded:self.send_header('Content-Encoding','gzip')
        self.end_headers();self.wfile.write(data);self.metric_bytes=getattr(self,'metric_bytes',0)+len(data)
    @diagnostics.observed
    def do_GET(self):
        self.metric_bytes=0;self.metric_status=0;started=time.monotonic()
        route=urlsplit(self.path).path
        route='blob' if route.startswith('/api/blobs/') else 'catalog' if route=='/api/resources' else 'health' if route in ('/','/health') else 'other'
        with self.server.metrics_lock:
            self.server.metrics['active']+=1;self.server.publish_metrics()
        try:self.handle_get()
        except (BrokenPipeError,ConnectionResetError,TimeoutError,AccessError) as error:
            self.metric_status=499;self.diagnostic_status=499;self.diagnostic_code='CLIENT_DISCONNECTED';self.diagnostic_error_type=type(error).__name__
        finally:
            self.access_finish()
            with self.server.metrics_lock:
                m=self.server.metrics;m['active']-=1;m['requests']+=1;m['bytes_sent']+=self.metric_bytes
                m['last_status']=self.metric_status;m['last_ms']=round((time.monotonic()-started)*1000);m['last_route']=route
                if self.metric_status>=400 or self.metric_status==0:m['errors']+=1
                m['recent']=(m['recent']+[{'time':time.time(),'route':route,'status':self.metric_status,'ms':m['last_ms'],'bytes':self.metric_bytes}])[-30:]
                self.server.publish_metrics()
    def handle_get(self):
        if urlsplit(self.path).path=='/api/projects' or urlsplit(self.path).path.startswith('/api/projects/'):
            return self.project_forward()
        if urlsplit(self.path).path.startswith('/api/ota/'):
            try:data=self.server.ota.route(urlsplit(self.path).path)
            except MirrorUnavailable as error:
                self.diagnostic_code=error.code;self.diagnostic_error_type=type(error).__name__
                self.server.ota_state(error)
                return self.reply(503,canonical({'error':error.code,'message':'�̼������ݲ����ã���鿴�����������־��'}))
            if data is not None and urlsplit(self.path).path=='/api/ota/firmware-release.txt':self.server.ota_state(validated_tag=data.decode('ascii'))
            return self.reply(200,data,'application/octet-stream') if data is not None else self.reply(404,b'OTA mirror unavailable','text/plain')
        if self.path=='/health' or (self.path=='/' and 'text/html' not in self.headers.get('Accept','')):return self.reply(200,canonical({'service':'FluxScope resource gateway','status':'ok','protocol':'hub-5','access_protocol':1 if self.server.access else 0,'paged':True,'bulk_catalog':True,'pc_workspace':True,'identity':self.server.identity,'ota':self.server.ota_state()}))
        public={'/access.html':'access.html','/access.js':'access.js','/device-design.css':'device-design.css','/device-adapter.css':'device-adapter.css','/device-shell.js':'device-shell.js','/favicon.svg':'favicon.svg','/action-icons.js':'action-icons.js','/':'pc.html','/pc.html':'pc.html','/pc.js':'pc.js','/workspace.html':'resources.html','/resources.html':'resources.html','/resources.js':'resources.js','/portal.css':'portal.css','/compute.html':'compute.html','/compute.js':'compute.js','/cloud-client.js':'cloud-client.js','/mobile-history.js':'mobile-history.js','/resource-catalog.js':'resource-catalog.js','/device-session.js':'device-session.js'}
        if urlsplit(self.path).path in public:
            name=public[urlsplit(self.path).path]
            p=ROOT/'web'/'portal'/name
            kind='text/html; charset=utf-8' if name.endswith('.html') else 'text/css; charset=utf-8' if name.endswith('.css') else 'application/javascript; charset=utf-8'
            return self.reply(200,p.read_bytes(),kind)
        # Public, strictly allowlisted UI assets; no library/config/runs or arbitrary filesystem access.
        studio_path=urlsplit(self.path).path
        studio_files={'ui-theme.css','workbench-layout.css','workbench-refinement.css','workbench-layout.js','canvas-axis.js','correlation-core.js','correlation-ui.js','correlation-worker.js','index.html','app.js','bridge.js','workspace-ui.js','device-ui.js','style.css','favicon.svg','gru-worker.js','parquet-worker.js','catalog.json','demo/raw.csv','demo/processed.csv','demo/model.flux.json','task-context.js','task-profiles.js','task-profiles.css','experiment-contract.js','sohuda-kernel.js','sd-client.js','navigation.js','experiment-tools.js','record-identity.js','analysis-plot.js','project-core.js','project-browser.js','project-ui.js','project-ui.css','instrument-ui.js','recording-ui.js','experiment-tools.css','workflow-core.js','offline-report.js','workflow-ui.js','sd-client.js','submission.js','resource-catalog.js'}
        if studio_path.startswith('/fluxscope/'):
            rel=studio_path[len('/fluxscope/'):] or 'index.html'
            if rel not in studio_files:return self.reply(404,b'Not found','text/plain')
            # Do not publish a modified local catalog; browser resources are intentionally empty.
            if rel=='catalog.json':return self.reply(200,canonical({'version':'1.2.2','models':[],'weights':[],'datasets':[]}))
            p=ROOT/'runtime'/'site'/rel
            types={'.html':'text/html; charset=utf-8','.js':'application/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.csv':'text/csv; charset=utf-8','.json':'application/json'}
            if rel=='index.html':
                html=p.read_text(encoding='utf-8').replace('<html ','<html data-device-host="cloud" ',1).replace('<script defer src="./sd-resources.js"></script>','').replace('<link rel="stylesheet" href="./sd-resources.css">','')
                return self.reply(200,html.encode('utf-8'),types[p.suffix])
            return self.reply(200,p.read_bytes(),types[p.suffix])
        if not self.resource_authorized():return
        u=urlsplit(self.path)
        if u.path=='/api/resources':
            if not u.query:
                if 'gzip' in self.headers.get('Accept-Encoding',''):return self.reply(200,self.server.payload_gzip,encoded=True)
                return self.reply(200,self.server.payload) # legacy clients
            q=parse_qs(u.query);group=q.get('group',['summary'])[0]
            counts={k:len(v) for k,v in self.server.catalog.items()}
            view=q.get('view',[''])[0]
            if view in ('index','detail'):
                generation=self.server.index_generation();revision=generation['revision']
                requested=q.get('revision',[''])[0]
                if requested and requested!=revision:return self.reply(409,b'{"error":"CATALOG_CHANGED"}')
                if view=='detail':
                    item=self.server.catalog_details.get((group,q.get('id',[''])[0]))
                    if item is None:return self.reply(404,b'{"error":"RESOURCE_MISSING"}')
                    return self.reply(200,canonical({'revision':revision,'item':item}))
                base=generation['base']
                if q.get('known_revision',[''])[0]==revision:return self.reply(200,canonical({**base,'unchanged':True}))
                try:part=int(q.get('part',['0'])[0])
                except ValueError:return self.reply(400,b'{"error":"Invalid catalog part"}')
                if part<0 or part>=len(generation['parts']):return self.reply(400,b'{"error":"Invalid catalog part"}')
                if part==0 and q.get('bulk',['0'])[0]=='1' and generation['snapshot'] is not None:
                    if 'gzip' in self.headers.get('Accept-Encoding',''):return self.reply(200,generation['gzip'],encoded=True)
                    return self.reply(200,generation['snapshot'])
                return self.reply(200,canonical({**base,'part':part,'next':part+1 if part+1<len(generation['parts']) else None,'items':generation['parts'][part]}))
            if group=='summary':return self.reply(200,canonical({'counts':counts,'paged':True,'bulk_catalog':True,'compute_enabled':bool(self.server.compute and self.server.compute.enabled())}))
            if group not in self.server.catalog:return self.reply(400,b'{"error":"Invalid group"}')
            if q.get('all',['0'])[0]=='1' and q.get('view',[''])[0]=='compact':
                select=q.get('purpose',[''])[0]=='select';key=(group,select)
                if key not in self.server.bulk_payload:
                    data=canonical({'group':group,'items':self.server.selection_group(group) if select else self.server.compact_group(group),'counts':counts,'bulk':True,'paged':True})
                    self.server.bulk_payload[key]=(data,gzip.compress(data,compresslevel=5,mtime=0))
                raw,zipped=self.server.bulk_payload[key]
                if 'gzip' in self.headers.get('Accept-Encoding',''):return self.reply(200,zipped,encoded=True)
                return self.reply(200,raw)
            try:page=max(1,int(q.get('page',['1'])[0]));limit=max(1,min(30,int(q.get('limit',['15'])[0])))
            except (ValueError,OverflowError):return self.reply(400,b'{"error":"Invalid page"}')
            term=q.get('q',[''])[0].casefold()[:100]
            rows=[r for r in self.server.catalog[group] if not term or term in ' '.join(str(r.get(k,'')) for k in ('name','original_id','collection','temperature','condition','kind')).casefold()]
            pages=max(1,(len(rows)+limit-1)//limit);page=min(page,pages)
            items=rows[(page-1)*limit:page*limit]
            if q.get('view',[''])[0]=='compact':
                lookup={r['id']:r for r in self.server.compact_group(group)}
                items=[lookup[r['id']] for r in items]
            return self.reply(200,canonical({'group':group,'items':items,'total':len(rows),'page':page,'pages':pages,'counts':counts,'paged':True,'protocol':'hub-3'}))
        m=re.fullmatch(r'/api/blobs/([a-f0-9]{64})',self.path)
        if not m or m[1] not in self.server.blobs:return self.reply(404,b'{"error":"Not found"}')
        p,size,mtime=self.server.blobs[m[1]]
        try:
            f=p.open('rb');st=os.fstat(f.fileno())
            if st.st_size!=size or st.st_mtime_ns!=mtime:f.close();return self.reply(409,b'{"error":"Resource changed; restart share service"}')
        except OSError:return self.reply(404,b'{"error":"Resource unavailable"}')
        with f:
            self.send_response(200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(size));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            for block in iter(lambda:f.read(65536),b''):
                self.access_check_stream()
                self.wfile.write(block);self.metric_bytes+=len(block)
    @diagnostics.observed
    def do_POST(self):
        self.metric_bytes=0;self.metric_status=0;started=time.monotonic()
        with self.server.metrics_lock:
            self.server.metrics['active']+=1;self.server.publish_metrics()
        try:self.handle_post()
        except (BrokenPipeError,ConnectionResetError,TimeoutError,AccessError) as error:
            self.metric_status=499;self.diagnostic_status=499;self.diagnostic_code='CLIENT_DISCONNECTED';self.diagnostic_error_type=type(error).__name__
        finally:
            self.access_finish()
            with self.server.metrics_lock:
                m=self.server.metrics;m['active']-=1;m['requests']+=1;m['bytes_sent']+=self.metric_bytes
                m['last_status']=self.metric_status;m['last_ms']=round((time.monotonic()-started)*1000);m['last_route']='job' if self.path=='/api/jobs' else 'other'
                if self.metric_status>=400 or self.metric_status==0:m['errors']+=1
                m['recent']=(m['recent']+[{'time':time.time(),'route':m['last_route'],'status':self.metric_status,'ms':m['last_ms'],'bytes':self.metric_bytes}])[-30:]
                self.server.publish_metrics()
    def handle_post(self):
        if urlsplit(self.path).path=="/api/access/pair":return self.access_pairing()
        self.metric_bytes=0
        if urlsplit(self.path).path=='/api/projects' or urlsplit(self.path).path.startswith('/api/projects/'):
            return self.project_forward()
        if self.path!='/api/jobs':return self.reply(405,b'{"error":"Read only"}')
        # Single-token inference is explicit; ordinary resource GET authorization is unchanged.
        # Browser requests are same-origin; reject cross-origin form submissions.
        if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply(415,b'{"error":"JSON required"}')
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=69632:raise JobError(400,'JOB_BODY')
            self.connection.settimeout(15)
            body=json.loads(self.rfile.read(n))
            if not isinstance(body,dict):raise JobError(400,'JOB_BODY')
            if body.get('action')=='project_api':
                if not self.server.compute:raise JobError(503,'PROJECT_SERVICE_UNAVAILABLE')
                return self.reply(200,canonical(self.server.compute.project_api(body)))
            if body.get('compute_only') is True:
                if not self.server.compute:raise JobError(403,'COMPUTE_DISABLED')
                self.server.compute.authenticate(body)
            elif not self.resource_authorized(observe=False):return
            if not self.server.compute:raise JobError(403,'COMPUTE_DISABLED')
            actor=self.server.compute.authenticate(body)
            if actor and getattr(self,'resource_actor',None) and actor['client']!=self.resource_actor['client']:raise JobError(403,'ACCESS_CLIENT_MISMATCH')
            self.access_start(actor,'compute')
            if body.get('action')=='catalog':
                self.server.compute.authenticate(body);group=body.get('group')
                if group not in ('models','weights','datasets'):raise JobError(400,'JOB_RESOURCE')
                return self.reply(200,canonical({'group':group,'items':self.server.selection_group(group),'bulk':True}))
            result=self.server.compute.handle(body)
            return self.reply(200,canonical(result))
        except AccessError as e:return self.reply(e.status,canonical({'error':e.code}))
        except sqlite3.Error:return self.reply(503,b'{"error":"ACCESS_STORE_UNAVAILABLE"}')
        except JobError as e:
            self.access_denied('compute',getattr(e,'actor',None))
            self.diagnostic_code=str(e).split(':')[0] if str(e).split(':')[0] in diagnostics.CODES else 'JOB_REJECTED'
            self.diagnostic_error_type=type(e).__name__
            return self.reply(e.status,canonical({'error':str(e),'request_id':getattr(self,'request_id','')}))
        except (ValueError,TypeError,TimeoutError) as e:
            self.diagnostic_error_type=type(e).__name__
            return self.reply(400,b'{"error":"JOB_INVALID"}')

    def project_forward(self):
        """Only this stable project namespace; never forward a local control URL."""
        import urllib.request,urllib.error
        if not self.server.compute:return self.reply(503,b'{"error":"PROJECT_SERVICE_UNAVAILABLE"}')
        auth=self.headers.get('Authorization','')
        if not auth.startswith('Bearer ') or not re.fullmatch(r'[A-Za-z0-9_-]{40,128}',auth[7:]):
            return self.reply(401,b'{"error":"PROJECT_AUTH_REQUIRED"}')
        if len(self.path)>2048 or any(c in self.path for c in ('\r','\n','\0')):
            return self.reply(400,b'{"error":"PROJECT_ROUTE_INVALID"}')
        headers={'X-Project-Key':auth[7:]};data=None
        if self.command=='POST':
            if self.headers.get('Content-Type','').split(';')[0]!='application/json':
                return self.reply(415,b'{"error":"PROJECT_JSON_REQUIRED"}')
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=2*1024**2:raise ValueError()
                self.connection.settimeout(15)
                data=self.rfile.read(size)
                if len(data)!=size:raise ValueError()
                body=json.loads(data)
                if not isinstance(body,dict):raise ValueError()
                headers['Content-Type']='application/json'
            except (ValueError,TypeError,JobError,TimeoutError):
                return self.reply(400,b'{"error":"PROJECT_BODY_INVALID"}')
        target='http://127.0.0.1:'+os.environ.get('HUB_INFERENCE_PORT','8879')+self.path
        request=urllib.request.Request(target,data=data,headers=headers,method=self.command)
        try:
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self,*args,**kwargs):return None
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
            with opener.open(request,timeout=30) as response:
                raw=response.read(260*1024**2+1)
                if len(raw)>260*1024**2:return self.reply(502,b'{"error":"PROJECT_RESPONSE_LIMIT"}')
                return self.reply(response.status,raw,response.headers.get('Content-Type','application/json'))
        except urllib.error.HTTPError as error:
            raw=error.read(65537)
            if len(raw)>65536:return self.reply(502,b'{"error":"PROJECT_RESPONSE_LIMIT"}')
            return self.reply(error.code,raw,'application/json')
        except (urllib.error.URLError,TimeoutError,OSError):
            return self.reply(503,b'{"error":"PROJECT_SERVICE_UNAVAILABLE"}')
        except Exception as e:
            self.diagnostic_error_type=type(e).__name__
            return self.reply(502,b'{"error":"JOB_LOCAL_SERVICE"}')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--host',default='127.0.0.1');ap.add_argument('--port',type=int,default=8766);ap.add_argument('--runtime',type=Path,default=RUNTIME);ap.add_argument('--prepare-only',action='store_true');a=ap.parse_args()
    if a.prepare_only:
        from prepare_cache import prepare
        prepare(a.runtime);return
    srv=ReadServer((a.host,a.port),load_token(),index(a.runtime),ROOT/'private'/'service-metrics.json',a.runtime,access=Registry(ROOT/'private'/'access-control.sqlite3'))
    ota=srv.ota_state();print('�̼����������'+ota['tag'] if ota['ready'] else '�̼�����δ������'+ota['code']+'����鿴�����������־���״�ʹ����ͬ���̼�����',flush=True)
    print('Resource service:',{k:len(v) for k,v in srv.catalog.items()},flush=True)
    print('http://127.0.0.1:'+str(a.port),flush=True)
    print('Read token saved in private/read-token.txt. Do not publish.',flush=True)
    try:srv.serve_forever()
    except KeyboardInterrupt:pass
    finally:srv.server_close()
if __name__=='__main__':main()
