"""Opt-in constrained remote inference; never expose local control API or execute client code."""
import os,json,hashlib,secrets,re,threading,time,sys,math,urllib.request,urllib.error,base64,binascii,csv,io
from pathlib import Path
from diagnostics import REQUEST_ID
from access_registry import AccessError

class JobError(Exception):
    def __init__(self,status,code):super().__init__(code);self.status=status

class RemoteCompute:
    def __init__(self,runtime,catalog,token_path):
        self.access=None
        self.runtime=runtime.resolve();self.catalog=catalog;self.token_path=token_path
        self.jobs={};self.lock=threading.Lock();self.last_start=0;self.results={};self.full_indexes={}
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def enabled(self):
        try:return bool(re.fullmatch(r'[A-Za-z0-9_-]{32,128}',self.token_path.read_text(encoding='ascii').strip()))
        except OSError:return False

    def project_api(self,body):
        """Compact JSON project calls for the existing device HTTPS relay.

        A project credential is checked by the inference API; neither resource
        nor compute tokens grant project access. No client URL is forwarded.
        """
        key=body.get('project_key');path=body.get('route');method=body.get('verb','GET')
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,128}',key):raise JobError(401,'PROJECT_AUTH_REQUIRED')
        if not isinstance(path,str) or len(path)>2048 or not re.fullmatch(r'/api/projects(?:/[A-Za-z0-9_./?-]+(?:[=&][A-Za-z0-9_%-]+)*)?',path) or re.search(r'/capsule(?:[/?]|$)',path) or method not in ('GET','POST'):
            raise JobError(400,'PROJECT_RELAY_ROUTE')
        payload=body.get('payload') if method=='POST' else None
        if method=='POST' and not isinstance(payload,dict):raise JobError(400,'PROJECT_BODY_INVALID')
        headers={'X-Project-Key':key,'Content-Type':'application/json'}
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        request=urllib.request.Request('http://127.0.0.1:'+os.environ.get('HUB_INFERENCE_PORT','8879')+path,
                                       data=json.dumps(payload,allow_nan=False).encode() if payload is not None else None,headers=headers,method=method)
        try:
            with opener.open(request,timeout=30) as response:
                raw=response.read(8*1024**2+1)
                if len(raw)>8*1024**2:raise JobError(413,'PROJECT_RELAY_RESPONSE_LIMIT')
                return json.loads(raw)
        except urllib.error.HTTPError as error:
            try:code=json.loads(error.read(65536)).get('error','PROJECT_REJECTED')
            except (ValueError,TypeError):code='PROJECT_REJECTED'
            raise JobError(error.code,code if re.fullmatch('[A-Z0-9_]{1,100}',str(code)) else 'PROJECT_REJECTED') from None
        except (urllib.error.URLError,TimeoutError,OSError):raise JobError(503,'PROJECT_SERVICE_UNAVAILABLE') from None
    def authenticate(self,body):
        if not isinstance(body,dict):raise JobError(400,'JOB_BODY')
        if not self.enabled():raise JobError(403,'COMPUTE_DISABLED')
        try:token=self.token_path.read_text(encoding='ascii').strip()
        except OSError:raise JobError(403,'COMPUTE_DISABLED')
        value=body.get('compute_token')
        if self.access:
            try:
                actor=self.access.authenticate(value,'compute')
                if actor:return actor
                if self.access.strict('compute'):raise JobError(403,'COMPUTE_MANAGED_REQUIRED')
            except AccessError as error:
                failure=JobError(error.status,error.code);failure.actor=getattr(error,'actor',None)
                raise failure from None
        if not isinstance(value,str) or not secrets.compare_digest(value,token):raise JobError(403,'COMPUTE_AUTH')
    def local(self,path,body=None,token=None):
        headers={'Content-Type':'application/json'}
        if REQUEST_ID.get():headers['X-Flux-Request-ID']=REQUEST_ID.get()
        if token:headers['X-Flux-Token']=token
        req=urllib.request.Request('http://127.0.0.1:'+os.environ.get('HUB_INFERENCE_PORT','8879')+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
        try:
            with self.opener.open(req,timeout=15) as r:
                raw=r.read(16*1024**2+1)
                if len(raw)>16*1024**2:raise JobError(502,'JOB_LOCAL_SIZE')
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            raise JobError(409 if e.code==400 else 502,'JOB_LOCAL_REJECTED: check VM inference log / active run') from e
        except (urllib.error.URLError,TimeoutError) as e:raise JobError(503,'JOB_LOCAL_OFFLINE: start configured local inference service') from e
    def pick(self,group,rid):
        r=next((r for r in self.catalog[group] if r['id']==rid),None)
        if r is None:raise JobError(400,'JOB_RESOURCE')
        return r
    def request(self,body,local_catalog):
        m=self.pick('models',body.get('model'));w=self.pick('weights',body.get('weight'));uploaded=body.get('data')=='upload'
        d=None if uploaded else self.pick('datasets',body.get('data'))
        if w.get('model_signature')!=m.get('signature') or w.get('model_id')!=m.get('original_id'):raise JobError(400,'JOB_MODEL_WEIGHT')
        if not uploaded and d.get('kind')!='normalized':raise JobError(400,'JOB_USE_NORMALIZED')
        if m.get('adapter','builtin')!='builtin' or m.get('files',{}).get('plugin_path'):raise JobError(400,'JOB_BUILTIN_ONLY')
        # Resolve the original registered IDs again on the actual inference server.
        try:
            lm,lw=[next(x for x in local_catalog[g] if x['id']==r['original_id']) for g,r in [('models',m),('weights',w)]]
            ld=self.upload_dataset(body,lm) if uploaded else next(x for x in local_catalog['datasets'] if x['id']==d['original_id'])
        except (StopIteration,KeyError):raise JobError(409,'JOB_CATALOG_CHANGED')
        if lm.get('adapter','builtin')!='builtin' or lm.get('plugin_path') or lw.get('model_id')!=lm['id'] or lw.get('sha256')!=w.get('files',{}).get('path',{}).get('sha256') or ld.get('kind')!='normalized':raise JobError(409,'JOB_CATALOG_CHANGED')
        # Only approved local resources, not newly imported arbitrary client paths/code.
        if any(x.get('hub_origin')=='cloud' or x.get('hub_sources') for x in (lm,lw,ld)):raise JobError(400,'JOB_LOCAL_ONLY')
        for row,field,remote in [(lw,'path',w)]+([] if uploaded else [(ld,'path',d)]):
            p=(self.runtime/row[field]).resolve()
            if (self.runtime/'library').resolve() not in p.parents or not p.is_file():raise JobError(409,'JOB_FILE')
            h=hashlib.sha256()
            with p.open('rb') as stream:
                for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
            if h.hexdigest()!=remote['files']['path']['sha256']:raise JobError(409,'JOB_CATALOG_CHANGED')
        from catalog_store import signature
        if signature(lm)!=signature(m):raise JobError(409,'JOB_CATALOG_CHANGED')
        features=lm.get('features',[])
        if not features or not set(features).issubset(ld.get('columns',[])):raise JobError(400,'JOB_FEATURES')
        rows=ld.get('rows')
        max_rows=250000 if lm.get('architecture','GRU') in ('GRU','LSTM','BiLSTM') else 20000
        if type(rows) is not int or not 0<rows<=max_rows:raise JobError(400,'JOB_ROW_LIMIT: model-specific maximum '+str(max_rows))
        specs=lm.get('outputs') or [{'id':'prediction'}]
        if len(specs)>8 or len(features)>16:raise JobError(400,'JOB_DIMENSION_LIMIT')
        targets={}
        if len(specs)==1 and ld.get('target') in ld.get('columns',[]) and ld.get('target') not in features:
            targets[specs[0]['id']]={'column':ld['target'],'factor':ld.get('target_factor',1)}
        # Use registered data semantics; no client-supplied interpreter, mapping, paths or code.
        experiment={}
        if lm.get('task_profile',{}).get('id')=='soh':
            if uploaded:raise JobError(400,'JOB_REGISTERED_EXPERIMENT_REQUIRED')
            try:
                packet=json.loads((self.runtime/ld['path']).read_text(encoding='utf-8-sig'));selection=body.get('group_selection')
                known={g['id'] for g in packet['display_groups']}
                if packet.get('format')!='fluxscope.experiment.v1' or not isinstance(selection,list) or not selection or len(selection)!=len(set(selection)) or any(not isinstance(x,str) or x not in known for x in selection):raise ValueError()
            except (ValueError,KeyError,OSError,TypeError):raise JobError(400,'JOB_EXPERIMENT_SELECTION')
            experiment={'group_selection':body['group_selection']}
        return {'python':sys.executable,'model_id':lm['id'],'weight_id':lw['id'],'dataset_id':ld['id'],'mapping':{},'targets':targets,'input_kind':'normalized','scaler_path':'','time_column':ld.get('time') or '', 'sample_interval':ld.get('sample_interval',1),'warmup':lw.get('warmup',ld.get('warmup',0)),'max_points':rows,'threads':1,'device':'cpu','speed':'max','format':ld.get('format') or {},'trusted_model':True,**experiment,**({'hub_upload':ld['path']} if uploaded else {})}
    UPLOAD_LIMIT=8*1024**2
    def upload_dir(self):
        p=self.runtime/'library'/'hub_uploads'
        p.mkdir(parents=True,exist_ok=True)
        if (self.runtime/'library').resolve() not in p.resolve().parents:raise JobError(409,'JOB_UPLOAD_PATH')
        return p
    def lookup_job(self,jid):
        rid=self.jobs.get(jid)
        if rid:return rid
        rid='RUN_hub_'+jid
        p=self.runtime/'runs'/rid/'request.json'
        try:
            if (self.runtime/'runs').resolve() not in p.resolve().parents:return None
            req=json.loads(p.read_text(encoding='utf-8'))
            if req.get('hub_job')==jid and re.fullmatch('[a-f0-9]{64}',req.get('hub_intent','')):return rid
        except (OSError,ValueError,TypeError):pass
        return None
    def intent(self,body):
        keys=('model','weight','data','normalized','upload_target','upload_time','upload_factor','upload_interval')+ (('group_selection',) if 'group_selection' in body else ())
        return hashlib.sha256(json.dumps({k:body.get(k) for k in keys},sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    def upload(self,jid,body):
        if self.lookup_job(jid):raise JobError(409,'JOB_ALREADY_STARTED')
        ext=body.get('format');total=body.get('total');offset=body.get('offset')
        if ext not in ('csv','parquet') or type(total) is not int or not 0<total<=self.UPLOAD_LIMIT or type(offset) is not int or not 0<=offset<total:raise JobError(400,'JOB_UPLOAD_SIZE')
        try:
            encoded=body['chunk']
            if not isinstance(encoded,str) or len(encoded)>65536:raise ValueError()
            raw=base64.b64decode(encoded,validate=True)
        except (ValueError,KeyError,TypeError,binascii.Error):raise JobError(400,'JOB_UPLOAD_CHUNK')
        if not raw or len(raw)>49152 or offset+len(raw)>total:raise JobError(400,'JOB_UPLOAD_SIZE')
        root=self.upload_dir();p=root/(jid+'.'+ext);meta=root/(jid+'.json')
        if p.is_symlink() or meta.is_symlink():raise JobError(409,'JOB_UPLOAD_PATH')
        if not meta.exists():
            if offset!=0:raise JobError(409,'JOB_UPLOAD_OFFSET')
            if sum(json.loads(x.read_text())['total'] for x in root.glob('*.json'))+total>128*1024**2 or len(list(root.glob('*.json')))>=128:raise JobError(429,'JOB_UPLOAD_QUOTA: ask server administrator to archive uploads')
            meta.write_text(json.dumps({'format':ext,'total':total}),encoding='ascii')
        if json.loads(meta.read_text())!={'format':ext,'total':total}:raise JobError(409,'JOB_UPLOAD_CHANGED')
        size=p.stat().st_size if p.exists() else 0
        if offset<size:
            with p.open('rb') as stream:stream.seek(offset);prefix=stream.read(len(raw))
            if prefix!=raw[:len(prefix)]:raise JobError(409,'JOB_UPLOAD_CHANGED')
            if len(prefix)<len(raw):
                with p.open('ab') as stream:stream.write(raw[len(prefix):])
        elif offset==size:
            with p.open('ab') as stream:stream.write(raw)
        else:raise JobError(409,'JOB_UPLOAD_OFFSET')
        return {'job':jid,'next_offset':offset+len(raw),'total':total}
    def upload_dataset(self,body,model):
        jid=body.get('job')
        if not isinstance(jid,str) or not re.fullmatch('[a-f0-9]{32}',jid):raise JobError(400,'JOB_ID')
        root=self.upload_dir();meta=root/(jid+'.json')
        try:
            if meta.is_symlink():raise ValueError()
            m=json.loads(meta.read_text());ext=m['format'];p=root/(jid+'.'+ext)
            if ext not in ('csv','parquet') or p.is_symlink() or p.stat().st_size!=m['total'] or not 0<m['total']<=self.UPLOAD_LIMIT:raise ValueError()
            if ext=='csv':
                with p.open(encoding='utf-8-sig',newline='') as stream:
                    reader=csv.reader(stream);cols=next(reader);cols=[v.strip() for v in cols]
                    if not 0<len(cols)<=32 or len(set(cols))!=len(cols):raise ValueError()
                    rows=0
                    for row in reader:
                        if len(row)!=len(cols):raise ValueError()
                        rows+=1
                        if rows>250000:raise ValueError()
            else:
                import pyarrow.parquet as pq
                pf=pq.ParquetFile(p);cols=pf.schema_arrow.names;rows=pf.metadata.num_rows
                if len(cols)>32 or sum(pf.metadata.row_group(i).total_byte_size for i in range(pf.metadata.num_row_groups))>64*1024**2:raise ValueError()
            if not rows or rows>250000 or len(set(cols))!=len(cols):raise ValueError()
            features=model.get('features',[]);target=body.get('upload_target','');axis=body.get('upload_time','');factor=body.get('upload_factor',1);step=body.get('upload_interval',1)
            if body.get('normalized') is not True or not set(features).issubset(cols) or not isinstance(target,str) or not isinstance(axis,str) or (target and (target not in cols or target in features)) or (axis and (axis not in cols or axis in features or axis==target)):raise ValueError()
            if type(factor) not in (int,float) or not math.isfinite(factor) or not factor or type(step) not in (int,float) or not math.isfinite(step) or step<=0:raise ValueError()
            # Worker validates finite values, exact feature mapping, and monotonic time using its existing data contract.
            return {'id':'upload_'+jid,'path':p.relative_to(self.runtime).as_posix(),'kind':'normalized','columns':cols,'rows':rows,'target':target,'target_factor':factor,'time':axis,'sample_interval':step,'format':{'delimiter':','} if ext=='csv' else {}}
        except (OSError,ValueError,TypeError,KeyError,StopIteration,ImportError) as e:raise JobError(400,'JOB_UPLOAD_DATA: verify format, normalized features, columns and size') from e
    def handle(self,body):
        actor=self.authenticate(body);action=body.get('action');jid=body.get('job')
        if not isinstance(jid,str) or not re.fullmatch('[a-f0-9]{32}',jid):raise JobError(400,'JOB_ID')
        with self.lock:
            if self.access and action not in ('history','node_info'):
                owner=actor['client'] if actor else 'legacy'
                create=action in ('start','upload') and self.lookup_job(jid) is None and not (self.upload_dir()/(jid+'.json')).exists()
                if not self.access.owns(jid,owner,claim=create):
                    if actor or self.access.owner(jid) is not None:raise JobError(403,'JOB_OWNER_DENIED')
            if action=='history':
                offset=body.get('offset',0)
                if type(offset) is not int or not 0<=offset<=100000:raise JobError(400,'JOB_HISTORY_OFFSET')
                runs=self.local('/api/history') or []
                items=[]
                for row in runs:
                    rid=row.get('id','') if isinstance(row,dict) else ''
                    if not re.fullmatch(r'RUN_hub_[a-f0-9]{32}',rid):continue
                    jid=rid[8:]
                    if self.lookup_job(jid)!=rid:continue
                    if self.access and not self.access.owns(jid,actor['client'] if actor else 'legacy'):
                        if actor or self.access.owner(jid) is not None:continue
                    items.append({'job':jid,'status':row.get('status','unknown'),'model':str(row.get('model',''))[:120],'dataset':str(row.get('dataset_id',''))[:160]})
                items.sort(key=lambda r:r['job'])
                return {'items':items[offset:offset+24],'offset':offset,'total':len(items),'next_offset':min(offset+24,len(items))}
            if action=='node_info':
                runs=self.local('/api/history') or []
                states=[x.get('status') for x in runs if isinstance(x,dict)]
                cpu=ram=None
                try:
                    import psutil
                    cpu=psutil.cpu_percent(interval=None);ram=psutil.virtual_memory().percent
                except (ImportError,OSError):pass
                return {'status':'online','running':sum(x in ('running','paused','loading','finalizing') for x in states),'queued':states.count('queued'),'cpu_percent':cpu,'ram_percent':ram}
            if action=='upload':return self.upload(jid,body)
            if action=='start':
                intent=self.intent(body)
                existing=self.lookup_job(jid)
                if existing:
                    if existing.startswith('RUN_hub_'):
                        old=json.loads((self.runtime/'runs'/existing/'request.json').read_text(encoding='utf-8'))
                        if old.get('hub_intent')!=intent:raise JobError(409,'JOB_INTENT_CHANGED')
                    return {'job':jid,'status':'accepted'}
                if time.monotonic()-self.last_start<3:raise JobError(429,'JOB_RATE')
                if len(self.jobs)>=128:self.jobs.pop(next(iter(self.jobs)))
                boot=self.local('/api/bootstrap');req=self.request(body,boot['catalog'])
                req.update(hub_job=jid,hub_intent=intent)
                self.last_start=time.monotonic()
                run=self.local('/api/start',req,boot['token'])
                rid=run.get('id','')
                if not re.fullmatch(r'RUN_[A-Za-z0-9_-]+',rid):raise JobError(502,'JOB_RUN_ID')
                if self.access:self.access.bind_run(jid,actor['client'] if actor else 'legacy',rid)
                self.jobs[jid]=rid
                return {'job':jid,'status':'accepted'}
            rid=self.lookup_job(jid)
            if not rid:raise JobError(404,'JOB_UNKNOWN: task not found; check job ID and server')
            if action=='context':
                return self.experiment_context(rid,jid,body.get('offset',0),body.get('result_version'))
            if action=='recover':
                boot=self.local('/api/bootstrap')
                return dict(self.local('/api/recover',{'id':rid},boot['token']),job=jid)
            if action=='cancel':
                info=self.local('/api/run?id='+rid)
                if info.get('status') in ('completed','stopped','failed','interrupted'):return {'job':jid,'status':info['status']}
                if info.get('control',{}).get('stop'):return {'job':jid,'status':'stopping'}
                boot=self.local('/api/bootstrap');self.local('/api/control',{'id':rid,'stop':True},boot['token'])
                return {'job':jid,'status':'stopping'}
            if action not in ('status','result','full','sample'):raise JobError(400,'JOB_ACTION')
            info=self.local('/api/run?id='+rid)
            state=info.get('status','unknown');rt=info.get('runtime') or {};summary=info.get('summary') or {}
            out={'job':jid,'status':state,'total':rt.get('total'),'processed':summary.get('processed'),'metrics':{k:summary.get(k) for k in ('RMSE','MAE','MAPE','scored','total_wall_seconds','target_metrics','group_metrics','aggregation')}}
            if out['processed'] is None:
                out['processed']=self.progress(rid)
            if state=='failed':out['error']='JOB_INFERENCE_FAILED: inspect VM worker.log'
            if action=='sample':
                if state not in ('completed','stopped'):raise JobError(409,'JOB_NOT_FINISHED')
                return self.sample_result(rid,jid,info,body.get('stride',0))
            if action=='full':
                if state not in ('completed','stopped'):raise JobError(409,'JOB_NOT_FINISHED')
                return self.full_result(rid,jid,info,body.get('offset',0),body.get('page_size',2048),body.get('encoding')=='rows-v1')
            if action=='result' and state in ('completed','stopped'):
                version=self.result_version(rid,summary)
                if rid not in self.results or self.results[rid].get('result_version')!=version:
                    if len(self.results)>=8:self.results.pop(next(iter(self.results)))
                    self.results[rid]=dict(self.result(rid,rt,summary),result_version=version)
                out.update(self.results[rid]);out['full_available']=True;out['compact_full']=True;out['sample_available']=info.get('request',{}).get('model',{}).get('task_profile',{}).get('id')!='soh';out['task_profile']=info.get('request',{}).get('model',{}).get('task_profile');out['warmup']=max(0,int(info.get('request',{}).get('warmup') or 0))
            return out
    def experiment_context(self,rid,jid,offset,version):
        """Bounded, authenticated chunks from this immutable job's registered input."""
        if type(offset) is not int or offset<0:raise JobError(400,'JOB_CONTEXT_OFFSET')
        info=self.local('/api/run?id='+rid);req=info.get('request') or {}
        if info.get('status') not in ('completed','stopped') or req.get('model',{}).get('task_profile',{}).get('id')!='soh':raise JobError(409,'JOB_CONTEXT_UNAVAILABLE')
        if version!=self.result_version(rid,info.get('summary') or {}):raise JobError(409,'JOB_RESULT_CHANGED')
        p=(self.runtime/req.get('data_path','')).resolve()
        if (self.runtime/'library').resolve() not in p.parents or not p.is_file() or not 0<p.stat().st_size<=32*1024**2:raise JobError(409,'JOB_CONTEXT_RESOURCE')
        raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
        if digest!=req.get('experiment_context_sha256'):raise JobError(409,'JOB_CONTEXT_CHANGED')
        if offset>=len(raw):raise JobError(400,'JOB_CONTEXT_OFFSET')
        part=raw[offset:offset+32768]
        return {'job':jid,'result_version':version,'sha256':digest,'offset':offset,'next_offset':offset+len(part),'total':len(raw),'chunk':base64.b64encode(part).decode('ascii')}
    def result_version(self,rid,summary):
        p=self.runtime/'runs'/rid/'events.jsonl'
        if (self.runtime/'runs').resolve() not in p.resolve().parents or not p.is_file():raise JobError(404,'JOB_RESULT')
        st=p.stat()
        return hashlib.sha256(json.dumps([rid,st.st_size,st.st_mtime_ns,summary],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    def full_result(self,rid,jid,info,offset,page_size=2048,compact=False):
        # Fixed, bounded pages from the finished run. No client file paths or local control credentials.
        if type(page_size) is not int or page_size not in (128,256,512,1024,2048):raise JobError(400,'JOB_RESULT_PAGE_SIZE')
        index_size=128
        summary=info.get('summary') or {};rt=info.get('runtime') or {};req=info.get('request') or {}
        count=summary.get('processed')
        if type(count) is not int or not 0<=count<=250000:raise JobError(502,'JOB_RESULT_LIMIT')
        if type(offset) is not int or not 0<=offset<=count or (offset%(index_size if compact else page_size) and offset!=count):raise JobError(400,'JOB_RESULT_OFFSET')
        path=self.runtime/'runs'/rid/'events.jsonl'
        if (self.runtime/'runs').resolve() not in path.resolve().parents or not path.is_file():raise JobError(404,'JOB_RESULT')
        stat=path.stat();fingerprint=(stat.st_size,stat.st_mtime_ns,count)
        cached=self.full_indexes.get(rid)
        if not cached or cached[0]!=fingerprint:
            offsets=[];n=0
            with path.open('rb') as stream:
                while True:
                    pos=stream.tell();line=stream.readline(65537)
                    if not line:break
                    if len(line)>65536 or not line.endswith(b'\n') or n>=count:raise JobError(502,'JOB_RESULT_INTEGRITY')
                    if n%index_size==0:offsets.append(pos)
                    n+=1
            if n!=count:raise JobError(502,'JOB_RESULT_INTEGRITY')
            if len(self.full_indexes)>=8:self.full_indexes.pop(next(iter(self.full_indexes)))
            cached=(fingerprint,offsets);self.full_indexes[rid]=cached
        fields=('row','time','axis_x','prediction','truth','error','is_scored','rmse','mae','scored','inference_ms','memory_MiB','memory_peak_MiB','features','outputs','group','sample_key','display_row')
        points=[]
        if offset<count:
            with path.open('rb') as stream:
                stream.seek(cached[1][offset//index_size])
                for _ in range(offset%index_size):stream.readline(65537)
                for i in range(offset,min(count,offset+page_size)):
                    row=json.loads(stream.readline(65537))
                    if row.get('row')!=i:raise JobError(502,'JOB_RESULT_INTEGRITY')
                    points.append({k:row[k] for k in fields if k in row})
        if (path.stat().st_size,path.stat().st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):raise JobError(409,'JOB_RESULT_CHANGED')
        if len(json.dumps(points,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())>4*1024**2:raise JobError(502,'JOB_RESULT_PAGE_SIZE')
        out={'job':jid,'result_version':self.result_version(rid,summary),'status':info['status'],'offset':offset,'next_offset':offset+len(points),'total':count,'points':points}
        if offset==0:
            runtime_keys=('status','total','original_rows','data_seconds','model_load_seconds','torch','numpy','device','warmup','features','weight_sha256','baseline_memory_MiB','output_unit','outputs')
            summary_keys=('status','processed','RMSE','MAE','scored','target_metrics','replay_wall_seconds','total_wall_seconds','inference_total_seconds','inference_mean_ms','inference_min_ms','inference_max_ms','inference_p50_ms','inference_p95_ms','inference_p99_ms','inference_first_ms','points_per_compute_second','memory_peak_MiB','memory_final_MiB','memory_sampling','cuda_peak_allocated_MiB','timing_scope','first_point_included','state_reset','MAPE','group_metrics','group_selection','aggregation','pooled_metrics')
            runtime={k:rt[k] for k in runtime_keys if k in rt}
            result_summary=dict(runtime,**{k:summary[k] for k in summary_keys if k in summary})
            model={k:req.get('model',{})[k] for k in ('id','name','architecture','adapter','features','outputs','output_factor','output_unit','output_name','task_profile') if k in req.get('model',{})}
            names={}
            for field,group in [('model','models'),('weight','weights'),('dataset','datasets')]:
                rid_local=req.get(field+'_id')
                match=next((x for x in self.catalog.get(group,[]) if x.get('original_id')==rid_local),{})
                names[field]=match.get('name') or ('�����ϴ�����' if field=='dataset' and req.get('hub_upload') else None) or (model.get('name') if field=='model' else rid_local) or 'δ��¼'
            request={k:req[k] for k in ('model_id','weight_id','dataset_id','mapping','targets','input_kind','time_column','sample_interval','warmup','max_points','axis_column','group_selection') if k in req}
            request['model']=model
            out['record']={'id':'RUN_remote_'+jid,'status':info['status'],'runtime':runtime,'summary':result_summary,'request':request,'remote_source':names}
        if compact:
            # Preserve presence vs null and every original numeric value; omit repeated key strings.
            keys=list(fields)
            out.pop('points')
            out['encoding']='rows-v1';out['keys']=keys
            out['rows']=[[sum(1<<i for i,k in enumerate(keys) if k in p),*[p.get(k) for k in keys]] for p in points]
        return out
    def sample_result(self,rid,jid,info,stride):
        if type(stride) is not int or not 0<=stride<=250000:raise JobError(400,'JOB_SAMPLE_STRIDE')
        first=self.full_result(rid,jid,info,0,128)
        count=first['total'];stride=max(1,stride,math.ceil(max(0,count-1)/1199))
        path=self.runtime/'runs'/rid/'events.jsonl'
        keys=('row','time','axis_x','prediction','truth','error','is_scored','rmse','mae','scored','inference_ms','memory_MiB','memory_peak_MiB','features','outputs','group','sample_key','display_row')
        points=[];n=0
        with path.open('rb') as stream:
            for i,line in enumerate(stream):
                if i>=count or len(line)>65536:raise JobError(502,'JOB_RESULT_INTEGRITY')
                n+=1
                if i%stride and i!=count-1:continue
                row=json.loads(line)
                if row.get('row')!=i:raise JobError(502,'JOB_RESULT_INTEGRITY')
                points.append({k:row[k] for k in keys if k in row})
        if n!=count or first['result_version']!=self.result_version(rid,info.get('summary') or {}):raise JobError(409,'JOB_RESULT_CHANGED')
        if len(json.dumps(points,separators=(',',':'),allow_nan=False).encode())>4*1024**2:raise JobError(502,'JOB_RESULT_PAGE_SIZE')
        return dict({k:first[k] for k in ('job','result_version','status','total','record')},stride=stride,points=points)
    def progress(self,rid):
        path=self.runtime/'runs'/rid/'events.jsonl'
        try:
            with path.open('rb') as f:
                f.seek(0,2);n=f.tell();f.seek(max(0,n-65536));b=f.read()
            lines=b.splitlines()
            if not b.endswith(b'\n'):lines=lines[:-1]
            if len(lines)>1 or n<=65536:return json.loads(lines[-1])['row']+1
        except (OSError,ValueError,IndexError,KeyError):pass
        return None
    def result(self,rid,rt,summary):
        # Read only this gateway's run. Downsample chart, retain full precision/metrics in VM.
        path=self.runtime/'runs'/rid/'events.jsonl'
        if (self.runtime/'runs').resolve() not in path.resolve().parents or not path.is_file():raise JobError(404,'JOB_RESULT')
        total=int(summary.get('processed') or 0);stride=max(1,math.ceil(total/1200));points=[]
        specs=rt.get('outputs') or [{'id':'prediction','label':'Prediction','unit':rt.get('output_unit','')}]
        features=rt.get('features') or []
        last=None
        with path.open(encoding='utf-8') as f:
            for i,line in enumerate(f):
                if i>=250000:raise JobError(502,'JOB_RESULT_LIMIT')
                r=json.loads(line);values=r.get('outputs') or {specs[0]['id']:r}
                point=[r['row'],r['time'],*[v for spec in specs for v in (values.get(spec['id'],{}).get('prediction'),values.get(spec['id'],{}).get('truth'))],*r.get('features',[])]
                last=point
                if i%stride==0:points.append(point)
        if last is not None and (not points or points[-1][0]!=last[0]):points.append(last)
        return {'points':points,'outputs':[{k:s[k] for k in ('id','label','unit') if k in s} for s in specs],'features':features,'chart_stride':stride,'full_rows':total}
