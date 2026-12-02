"""Opt-in constrained remote inference; never expose local control API or execute client code."""
import os,json,hashlib,secrets,re,threading,time,sys,math,urllib.request,urllib.error
from pathlib import Path

class JobError(Exception):
    def __init__(self,status,code):super().__init__(code);self.status=status

class RemoteCompute:
    def __init__(self,runtime,catalog,token_path):
        self.runtime=runtime.resolve();self.catalog=catalog;self.token_path=token_path
        self.jobs={};self.lock=threading.Lock();self.last_start=0;self.results={};self.full_indexes={}
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def enabled(self):
        try:return bool(re.fullmatch(r'[A-Za-z0-9_-]{32,128}',self.token_path.read_text(encoding='ascii').strip()))
        except OSError:return False
    def authenticate(self,body):
        if not isinstance(body,dict):raise JobError(400,'JOB_BODY')
        if not self.enabled():raise JobError(403,'COMPUTE_DISABLED')
        try:token=self.token_path.read_text(encoding='ascii').strip()
        except OSError:raise JobError(403,'COMPUTE_DISABLED')
        value=body.get('compute_token')
        if not isinstance(value,str) or not secrets.compare_digest(value,token):raise JobError(403,'COMPUTE_AUTH')
    def local(self,path,body=None,token=None):
        headers={'Content-Type':'application/json'}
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
        m=self.pick('models',body.get('model'));w=self.pick('weights',body.get('weight'));d=self.pick('datasets',body.get('data'))
        if w.get('model_signature')!=m.get('signature') or w.get('model_id')!=m.get('original_id'):raise JobError(400,'JOB_MODEL_WEIGHT')
        if d.get('kind')!='normalized':raise JobError(400,'JOB_USE_NORMALIZED')
        if m.get('adapter','builtin')!='builtin' or m.get('files',{}).get('plugin_path'):raise JobError(400,'JOB_BUILTIN_ONLY')
        # Resolve the original registered IDs again on the actual inference server.
        try:lm,lw,ld=[next(x for x in local_catalog[g] if x['id']==r['original_id']) for g,r in [('models',m),('weights',w),('datasets',d)]]
        except (StopIteration,KeyError):raise JobError(409,'JOB_CATALOG_CHANGED')
        if lm.get('adapter','builtin')!='builtin' or lm.get('plugin_path') or lw.get('model_id')!=lm['id'] or lw.get('sha256')!=w.get('files',{}).get('path',{}).get('sha256') or ld.get('kind')!='normalized':raise JobError(409,'JOB_CATALOG_CHANGED')
        # Only approved local resources, not newly imported arbitrary client paths/code.
        if any(x.get('hub_origin')=='cloud' or x.get('hub_sources') for x in (lm,lw,ld)):raise JobError(400,'JOB_LOCAL_ONLY')
        for row,field,remote in [(lw,'path',w),(ld,'path',d)]:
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
        return {'python':sys.executable,'model_id':lm['id'],'weight_id':lw['id'],'dataset_id':ld['id'],'mapping':{},'targets':targets,'input_kind':'normalized','scaler_path':'','time_column':ld.get('time') or '', 'sample_interval':1,'warmup':lw.get('warmup',ld.get('warmup',0)),'max_points':rows,'threads':1,'device':'cpu','speed':'max','format':ld.get('format') or {},'trusted_model':True}
    def handle(self,body):
        self.authenticate(body);action=body.get('action');jid=body.get('job')
        if not isinstance(jid,str) or not re.fullmatch('[a-f0-9]{32}',jid):raise JobError(400,'JOB_ID')
        with self.lock:
            if action=='start':
                if jid in self.jobs:return {'job':jid,'status':'accepted'}
                if time.monotonic()-self.last_start<3:raise JobError(429,'JOB_RATE')
                if len(self.jobs)>=128:raise JobError(429,'JOB_LIMIT: restart gateway after saving results')
                boot=self.local('/api/bootstrap');req=self.request(body,boot['catalog'])
                self.last_start=time.monotonic()
                run=self.local('/api/start',req,boot['token'])
                rid=run.get('id','')
                if not re.fullmatch(r'RUN_[A-Za-z0-9_-]+',rid):raise JobError(502,'JOB_RUN_ID')
                self.jobs[jid]=rid
                return {'job':jid,'status':'accepted'}
            rid=self.jobs.get(jid)
            if not rid:raise JobError(404,'JOB_UNKNOWN: gateway restarted or job not found')
            if action=='cancel':
                boot=self.local('/api/bootstrap');self.local('/api/control',{'id':rid,'stop':True},boot['token'])
                return {'job':jid,'status':'stopping'}
            if action not in ('status','result','full'):raise JobError(400,'JOB_ACTION')
            info=self.local('/api/run?id='+rid)
            state=info.get('status','unknown');rt=info.get('runtime') or {};summary=info.get('summary') or {}
            out={'job':jid,'status':state,'total':rt.get('total'),'processed':summary.get('processed'),'metrics':{k:summary.get(k) for k in ('RMSE','MAE','scored','total_wall_seconds','target_metrics')}}
            if out['processed'] is None:
                out['processed']=self.progress(rid)
            if state=='failed':out['error']='JOB_INFERENCE_FAILED: inspect VM worker.log'
            if action=='full':
                if state not in ('completed','stopped'):raise JobError(409,'JOB_NOT_FINISHED')
                return self.full_result(rid,jid,info,body.get('offset',0))
            if action=='result' and state in ('completed','stopped'):
                if rid not in self.results:
                    if len(self.results)>=8:self.results.pop(next(iter(self.results)))
                    self.results[rid]=self.result(rid,rt,summary)
                out.update(self.results[rid]);out['full_available']=True;out['warmup']=max(0,int(info.get('request',{}).get('warmup') or 0))
            return out
    def full_result(self,rid,jid,info,offset):
        # Fixed, bounded pages from the finished run. No client file paths or local control credentials.
        page_size=2048
        summary=info.get('summary') or {};rt=info.get('runtime') or {};req=info.get('request') or {}
        count=summary.get('processed')
        if type(count) is not int or not 0<=count<=250000:raise JobError(502,'JOB_RESULT_LIMIT')
        if type(offset) is not int or not 0<=offset<=count or (offset%page_size and offset!=count):raise JobError(400,'JOB_RESULT_OFFSET')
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
                    if n%page_size==0:offsets.append(pos)
                    n+=1
            if n!=count:raise JobError(502,'JOB_RESULT_INTEGRITY')
            if len(self.full_indexes)>=8:self.full_indexes.pop(next(iter(self.full_indexes)))
            cached=(fingerprint,offsets);self.full_indexes[rid]=cached
        fields=('row','time','axis_x','prediction','truth','error','is_scored','rmse','mae','scored','inference_ms','memory_MiB','memory_peak_MiB','features','outputs')
        points=[]
        if offset<count:
            with path.open('rb') as stream:
                stream.seek(cached[1][offset//page_size])
                for i in range(offset,min(count,offset+page_size)):
                    row=json.loads(stream.readline(65537))
                    if row.get('row')!=i:raise JobError(502,'JOB_RESULT_INTEGRITY')
                    points.append({k:row[k] for k in fields if k in row})
        if (path.stat().st_size,path.stat().st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):raise JobError(409,'JOB_RESULT_CHANGED')
        if len(json.dumps(points,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())>4*1024**2:raise JobError(502,'JOB_RESULT_PAGE_SIZE')
        out={'job':jid,'status':info['status'],'offset':offset,'next_offset':offset+len(points),'total':count,'points':points}
        if offset==0:
            runtime_keys=('status','total','original_rows','data_seconds','model_load_seconds','torch','numpy','device','warmup','features','weight_sha256','baseline_memory_MiB','output_unit','outputs')
            summary_keys=('status','processed','RMSE','MAE','scored','target_metrics','replay_wall_seconds','total_wall_seconds','inference_total_seconds','inference_mean_ms','inference_min_ms','inference_max_ms','inference_p50_ms','inference_p95_ms','inference_p99_ms','inference_first_ms','points_per_compute_second','memory_peak_MiB','memory_final_MiB','memory_sampling','cuda_peak_allocated_MiB','timing_scope','first_point_included','state_reset')
            runtime={k:rt[k] for k in runtime_keys if k in rt}
            result_summary=dict(runtime,**{k:summary[k] for k in summary_keys if k in summary})
            model={k:req.get('model',{})[k] for k in ('id','name','architecture','adapter','features','outputs','output_factor','output_unit','output_name') if k in req.get('model',{})}
            names={}
            for field,group in [('model','models'),('weight','weights'),('dataset','datasets')]:
                rid_local=req.get(field+'_id')
                match=next((x for x in self.catalog.get(group,[]) if x.get('original_id')==rid_local),{})
                names[field]=match.get('name') or (model.get('name') if field=='model' else rid_local) or '未记录'
            request={k:req[k] for k in ('model_id','weight_id','dataset_id','mapping','targets','input_kind','time_column','sample_interval','warmup','max_points','axis_column') if k in req}
            request['model']=model
            out['record']={'id':'RUN_remote_'+jid,'status':info['status'],'runtime':runtime,'summary':result_summary,'request':request,'remote_source':names}
        return out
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
