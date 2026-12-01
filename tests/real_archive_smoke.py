"""Validate 8 source combinations on one real checkpoint and 64 observations.
Uses a simulated USB HTTP gateway with an actual authenticated cloud service.
No experiment files included in the deliverable; isolated CPU workers only.
"""
import csv,itertools,json,os,shutil,socket,subprocess,sys,tempfile,threading,time,urllib.request,urllib.error,zipfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'cloud'))
from catalog_store import ingest_zip,read_catalog

def test(archive,report):
 with tempfile.TemporaryDirectory(prefix='hub-smoke-') as td:
  temp=Path(td);store=temp/'store';report['registration']=ingest_zip(archive,store);cloud=read_catalog(store);print(report['registration'],flush=True)
  token='read-test-only-0123456789abcdef';env=os.environ.copy();env.update(FLUXSCOPE_STORE=str(store),FLUXSCOPE_READ_TOKEN=token,FLUXSCOPE_ADMIN_TOKEN='admin-test-only-0123456789abcdef',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',PYTHONIOENCODING='utf-8');env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
  with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
  proc=subprocess.Popen([sys.executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port',str(port),'--log-level','warning'],cwd=ROOT/'cloud',env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
  proxy=None
  try:
   origin='http://127.0.0.1:'+str(port);opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
   for _ in range(100):
    if proc.poll() is not None:raise RuntimeError(proc.stderr.read().decode(errors='replace'))
    try:
     with opener.open(origin+'/',timeout=.5):break
    except OSError:time.sleep(.1)
   else:raise TimeoutError('Cloud startup')
   try:opener.open(origin+'/api/resources',timeout=3);raise AssertionError('Missing auth accepted')
   except urllib.error.HTTPError as e:assert e.code==401
   class Proxy(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
     u=urlparse(self.path)
     if u.path=='/api/hub/resources':path='/api/resources'
     elif u.path=='/api/hub/blob':path='/api/blobs/'+parse_qs(u.query)['sha'][0]
     else:self.send_error(404);return
     with opener.open(urllib.request.Request(origin+path,headers={'Authorization':'Bearer '+token}),timeout=10) as f:
      self.send_response(200);self.send_header('Content-Type',f.headers['Content-Type']);self.end_headers();shutil.copyfileobj(f,self.wfile)
   proxy=ThreadingHTTPServer(('127.0.0.1',0),Proxy);threading.Thread(target=proxy.serve_forever,daemon=True).start();os.environ['FLUXSCOPE_HUB_URL']='http://127.0.0.1:'+str(proxy.server_port)
   work=temp/'runtime';shutil.copytree(ROOT/'runtime',work,ignore=shutil.ignore_patterns('__pycache__','library','runs','reports','Archive','packages'))
   with zipfile.ZipFile(archive) as z:
    idx=next(x for x in z.namelist() if x.endswith('/config/catalog.json') or x=='config/catalog.json');pre=idx[:-len('config/catalog.json')];c=json.loads(z.read(idx));m=next(x for x in c['models'] if x['architecture']=='GRU' and len(x['features'])==3);w=next(x for x in c['weights'] if x['model_id']==m['id']);d=next(x for x in c['datasets'] if x['kind']=='normalized' and all(x[k]==w[k] for k in ('dataset','temperature','condition')))
    for r in (m,w,d):
     for k in ('path','config','scaler','plugin_path'):
      if r.get(k):
       target=work/r[k];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(pre+r[k]))
    (work/'config/catalog.json').write_text(json.dumps({'models':[m],'weights':[w],'datasets':[d]},ensure_ascii=False),encoding='utf8')
   sys.path.insert(0,str(work));from app.hub import resolve;from app.server import start_run,run_info,JOBS
   ids={'model':m['id'],'weight':w['id'],'data':d['id']};groups={'model':'models','weight':'weights','data':'datasets'};remote={k:next(x['id'] for x in cloud[g] if x['original_id']==ids[k]) for k,g in groups.items()};report['fixture']={'architecture':m['architecture'],'dataset_family':d['dataset_name'],'temperature':d['temperature'],'condition':d['condition'],'points':64,'warmup':w['warmup']};baseline=None
   for combo in itertools.product(['local','cloud'],repeat=3):
    spec={'trust_cloud':True,**{k:{'source':v,'id':(ids if v=='local' else remote)[k]} for k,v in zip(('data','model','weight'),combo)}};r=resolve(spec)
    req=dict(model_id=r['model']['id'],weight_id=r['weight']['id'],dataset_id=r['data']['id'],python=sys.executable,device='cpu',threads=1,mapping={k:k for k in m['features']},targets={'SOC':{'column':d['target'],'factor':d['target_factor']}},input_kind='normalized',scaler_path='',time_column=d['time'],warmup=w['warmup'],max_points=64,sample_interval=1,speed='max',trusted_model=True)
    jid=start_run(req)['id'];worker=JOBS[jid]['process']
    try:worker.wait(timeout=45)
    except subprocess.TimeoutExpired:worker.terminate();worker.wait(timeout=10);raise TimeoutError('Worker timeout; no retry')
    folder=work/'runs'/jid;info=run_info(jid)
    if info['status']!='completed':raise RuntimeError((folder/'worker.log').read_text(errors='replace')[-1500:])
    with (folder/'predictions.csv').open(encoding='utf-8-sig',newline='') as f:values=[float(x['prediction']) for x in csv.DictReader(f)]
    assert len(values)==64
    if baseline is None:baseline=values
    delta=max(abs(x-y) for x,y in zip(baseline,values));assert delta<1e-7
    row={'sources':dict(zip(('data','model','weight'),combo)),'status':'PASS','points':len(values),'max_delta':delta};report['cases'].append(row);print(row,flush=True)
   report.update(status='PASS',auth_missing_rejected=True)
  finally:
   if proxy:proxy.shutdown();proxy.server_close()
   proc.terminate()
   try:proc.wait(timeout=5)
   except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':
 report={'status':'RUNNING','boundary':'real CPU worker, HTTP cloud, simulated USB proxy; no physical ESP32 or GPU test','cases':[]};out=Path(sys.argv[2] if len(sys.argv)>2 else ROOT/'reports/real_archive.json')
 try:test(sys.argv[1],report)
 except Exception as e:report.update(status='FAIL',error=str(e));raise
 finally:out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
