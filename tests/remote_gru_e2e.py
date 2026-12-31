"""Real CPU GRU worker on synthetic data, through authenticated HTTP gateway."""
import json,sys,tempfile,shutil,subprocess,time,threading,urllib.request,urllib.error,hashlib,math,socket,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'runtime')]
from share_vm import ReadServer,index
from prepare_cache import prepare
from remote_compute import RemoteCompute
from access_registry import Registry
from models.network import Network
import torch,pandas as pd
torch.set_num_threads(1)

def test():
 with tempfile.TemporaryDirectory() as d:
  temp=Path(d);rt=temp/'runtime';shutil.copytree(ROOT/'runtime',rt,ignore=shutil.ignore_patterns('library','runs','Archive','reports','__pycache__'))
  lib=rt/'library';lib.mkdir(exist_ok=True);w=lib/'sample.pt';data=lib/'sample.csv'
  torch.manual_seed(42);torch.save({'model':Network(input_dim=3,hidden=8,bottleneck=4,projection=6,head_dim=5).state_dict()},w)
  pd.DataFrame({'V':[.2+i/200 for i in range(64)],'I':[.4]*64,'T':[.5]*64,'SOC':[1-i/100 for i in range(64)]}).to_csv(data,index=False)
  wh=hashlib.sha256(w.read_bytes()).hexdigest()
  raw={'models':[{'id':'m','name':'GRU','architecture':'GRU','adapter':'builtin','features':['V','I','T'],'output_factor':100}], 'weights':[{'id':'w','name':'test','model_id':'m','path':'library/sample.pt','sha256':wh,'warmup':31}], 'datasets':[{'id':'d','name':'test','kind':'normalized','path':'library/sample.csv','columns':['V','I','T','SOC'],'rows':64,'target':'SOC','target_factor':100}]}
  (rt/'config'/'catalog.json').write_text(json.dumps(raw))
  prepare(rt);cat,blobs=index(rt);assert 'parquet' in cat['datasets'][0]['files']
  assert pd.read_csv(data).shape==pd.read_parquet(blobs[cat['datasets'][0]['files']['parquet']['sha256']][0]).shape
  token='a'*40;ct='b'*40;tp=temp/'compute-token.txt';tp.write_text(ct)
  access=Registry(temp/'access.db') if '--managed' in sys.argv else None
  client=None
  if access:
   invitation=access.invite();pair=access.pair(invitation['invitation'],'synthetic CPU client','127.0.0.1')
   client=pair['client'];access.approve(client,{'resource':None,'compute':None},0)
   issued=access.claim(pair['pairing'],pair['claim_secret'])['tokens'];token=issued['resource'];ct=issued['compute']
  tls='--huawei' in sys.argv
  if tls:
   import ssl
   sys.path.insert(0,str(ROOT/'huawei'))
   from gateway import TLSReadServer,context
   cert=temp/'cert.pem';key=temp/'key.pem'
   subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   server=TLSReadServer(('127.0.0.1',0),'a'*40,(cat,blobs),context(cert,key),temp/'metrics.json')
   from access_gateway import attach
   attach(server,access)
  else:server=ReadServer(('127.0.0.1',0),'a'*40,(cat,blobs),access=access)
  gateway_url=('https' if tls else 'http')+'://127.0.0.1:'+str(server.server_port)
  with socket.socket() as probe:probe.bind(('127.0.0.1',0));native_port=probe.getsockname()[1]
  os.environ['HUB_INFERENCE_PORT']=str(native_port)
  server.compute=RemoteCompute(rt,cat,tp);server.compute.access=access
  th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
  code_rt=ROOT/'runtime' if tls else rt
  child_env=dict(os.environ)
  if tls:child_env['FLUXSCOPE_DATA_ROOT']=str(rt)
  local=subprocess.Popen([sys.executable,str(code_rt/'main.py'),'serve','--no-browser','--port',str(native_port)],cwd=rt,env=child_env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  handlers=[urllib.request.ProxyHandler({})]
  if tls:handlers.append(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
  opener=urllib.request.build_opener(*handlers)
  def post(body,auth=None):
   if auth is None:auth=token
   request=urllib.request.Request(gateway_url+'/api/jobs',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+auth,'Content-Type':'application/json'})
   with opener.open(request,timeout=25) as f:return json.load(f)
  try:
   for _ in range(80):
    if local.poll() is not None:raise RuntimeError('Local service stopped')
    try:
     with opener.open('http://127.0.0.1:'+str(native_port)+'/api/bootstrap',timeout=1):break
    except OSError:time.sleep(.1)
   else:raise RuntimeError('Local server not ready')
   body={'action':'start','job':'1'*32,'compute_token':ct,'model':cat['models'][0]['id'],'weight':cat['weights'][0]['id'],'data':cat['datasets'][0]['id']}
   for auth,compute,status in [('wrong',ct,401),(token,'wrong',403)]:
    try:post(dict(body,compute_token=compute),auth);raise AssertionError('unauthorized job')
    except urllib.error.HTTPError as e:assert e.code==status,e.code
   assert post({'action':'catalog','group':'models','compute_token':ct,'compute_only':True},'')['items'][0]['id']==cat['models'][0]['id']
   try:post({'action':'catalog','group':'models','compute_token':'bad','compute_only':True},'');raise AssertionError('unauthorized catalog')
   except urllib.error.HTTPError as e:assert e.code==403
   assert post(dict(body,compute_only=True),'')['status']=='accepted'
   assert post(body)['status']=='accepted'
   if access:
    def change(action,**kw):
     current=next(c for c in access.snapshot()['clients'] if c['id']==client)
     return access.change(client,action,current['version'],**kw)
    change('block',reason='synthetic keep-job regression')
    try:post(dict(body,action='status',compute_only=True),'');raise AssertionError('blocked client accessed job')
    except urllib.error.HTTPError as error:assert error.code==403
    for _ in range(100):
     with opener.open('http://127.0.0.1:'+str(native_port)+'/api/run?id=RUN_hub_'+body['job'],timeout=5) as response:actual=json.load(response)
     if actual['status'] in ('completed','failed','interrupted','stopped'):break
     time.sleep(.1)
    assert actual['status']=='completed',actual
    change('unblock');token=change('issue',scope='resource',expires=None)['token'];ct=change('issue',scope='compute',expires=None)['token'];body['compute_token']=ct
    assert access.owner(body['job'])==client
   query={'action':'status','job':body['job'],'compute_token':ct}
   for _ in range(100):
    result=post(query)
    if result['status'] in ('completed','failed','interrupted'):break
    time.sleep(.3)
   assert result['status']=='completed',result
   r=post(dict(query,action='result'));assert r['full_rows']==64 and len(r['points'])==64
   assert r['metrics']['scored']==33 and math.isfinite(r['metrics']['RMSE'])
   assert r['full_available'] is True and len(r['result_version'])==64
   server.compute=RemoteCompute(rt,cat,tp);server.compute.access=access
   assert post(query)['status']=='completed'
   assert post(body)['status']=='accepted'
   try:post(dict(body,data='different'));raise AssertionError('changed intent accepted')
   except urllib.error.HTTPError as e:assert e.code==409
   assert len(list((rt/'runs').glob('RUN_*')))==1
   page=post(dict(query,action='full',offset=0));assert page['total']==64 and page['next_offset']==64
   assert page['result_version']==r['result_version']
   assert page['record']['summary']['scored']==33 and 'python' not in page['record']['runtime']
   sampled=post(dict(query,action='sample',stride=5,compute_only=True),'');assert sampled['stride']==5 and [p['row'] for p in sampled['points']]==list(range(0,64,5))+[63]
   assert sampled['record']['summary']['scored']==33
   events=[json.loads(l) for l in next((rt/'runs').glob('RUN_*/events.jsonl')).read_text().splitlines()]
   assert all(p['prediction']==e['prediction'] and p['truth']==e['truth'] and p['features']==e['features'] and p['is_scored']==e['is_scored'] for p,e in zip(page['points'],events))
   try:post(dict(query,action='full',offset=1));raise AssertionError('bad offset')
   except urllib.error.HTTPError as e:assert e.code==400
   full=next((rt/'runs').glob('RUN_*/predictions.csv'));df=pd.read_csv(full);assert len(df)==64
   assert max(abs(row[2]-df.iloc[i]['prediction']) for i,row in enumerate(r['points']))<1e-10
   import base64
   jid='2'*32;raw=data.read_bytes();upload={'action':'upload','job':jid,'compute_token':ct,'format':'csv','total':len(raw),'offset':0,'chunk':base64.b64encode(raw).decode()}
   assert post(upload)['next_offset']==len(raw);assert post(upload)['next_offset']==len(raw)
   time.sleep(3.1)
   assert post(dict(body,job=jid,data='upload',normalized=True,upload_target='SOC',upload_factor=100))['status']=='accepted'
   for _ in range(100):
    status=post(dict(query,job=jid))
    if status['status'] in ('completed','failed','interrupted'):break
    time.sleep(.3)
   assert status['status']=='completed',status
   packed=post(dict(query,job=jid,action='full',offset=0,page_size=128,encoding='rows-v1'))
   assert packed['total']==64 and len(packed['rows'])==64
   assert [{k:x[i+1] for i,k in enumerate(packed['keys']) if x[0]&(1<<i)} for x in packed['rows']][0]['prediction']==page['points'][0]['prediction']
   # Real Parquet upload through the same gateway, not merely an import mock.
   jid='3'*32;raw=blobs[cat['datasets'][0]['files']['parquet']['sha256']][0].read_bytes()
   for offset in range(0,len(raw),49152):
    chunk=raw[offset:offset+49152]
    assert post({'action':'upload','job':jid,'compute_token':ct,'format':'parquet','total':len(raw),'offset':offset,'chunk':base64.b64encode(chunk).decode()})['next_offset']==offset+len(chunk)
   time.sleep(3.1)
   assert post(dict(body,job=jid,data='upload',normalized=True,upload_target='SOC',upload_factor=100))['status']=='accepted'
   for _ in range(100):
    status=post(dict(query,job=jid))
    if status['status'] in ('completed','failed','interrupted'):break
    time.sleep(.3)
   assert status['status']=='completed',status
   assert post(dict(query,job=jid,action='result'))['full_rows']==64
   assert post(dict(query,job=jid,action='cancel'))['status']=='completed'

   # Kill a real stateful worker mid-sequence, then recover its original prefix.
   baseline=rt/'runs'/('RUN_hub_'+body['job'])
   folder=rt/'runs'/'RUN_recovery_ci';folder.mkdir()
   request=json.loads((baseline/'request.json').read_text(encoding='utf-8'))
   request.pop('hub_job',None);request.pop('hub_intent',None)
   (folder/'request.json').write_text(json.dumps(request),encoding='utf-8')
   (folder/'control.json').write_text(json.dumps({'speed':'1','paused':False,'stop':False}),encoding='utf-8')
   worker=subprocess.Popen([sys.executable,'-u',str(rt/'app/worker.py'),str(folder/'request.json')],cwd=rt,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   def local_api(path,body=None):
    headers={}
    if body is not None:
     headers={'X-Flux-Token':local_api('/api/bootstrap')['token'],'Content-Type':'application/json'}
    req=urllib.request.Request('http://127.0.0.1:'+str(native_port)+''+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
    with opener.open(req,timeout=10) as response:return json.load(response)
   def until_status(run_id,terminal=('completed','failed','stopped'),limit=150):
    for _ in range(limit):
     state=local_api('/api/run?id='+run_id)
     if state['status'] in terminal:return state
     time.sleep(.2)
    raise AssertionError('run did not reach '+str(terminal)+': '+str(state['status']))
   def prefix(path):
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True) if line.endswith(b'\n')] if path.exists() else []
   try:
    for _ in range(150):
     if worker.poll() is not None:raise AssertionError('test worker exited before interruption')
     if len(prefix(folder/'events.jsonl'))>=4:break
     time.sleep(.1)
    else:raise AssertionError('no checkpoints before simulated crash')
   finally:
    if worker.poll() is None:
     # A Windows venv interpreter can be a launcher; kill this fixture family.
      if os.name=='nt':
       import psutil
       owned=psutil.Process(worker.pid);children=owned.children(recursive=True)
       for child in reversed(children):
        try:child.kill()
        except psutil.NoSuchProcess:pass
       owned.kill();psutil.wait_procs(children,timeout=10)
      else:worker.kill()
    worker.wait(timeout=10)
   saved=prefix(folder/'events.jsonl');assert 4<=len(saved)<64
   stopped=local_api('/api/run?id='+folder.name)
   assert stopped['status']=='interrupted',{'status':stopped['status'],'runtime':stopped['runtime'],'worker_exit':worker.returncode}
   # A torn last record must be discarded, not interpreted as a valid prediction.
   with (folder/'events.jsonl').open('wb') as out:
    for point in saved:out.write((json.dumps(point)+'\n').encode())
    out.write(b'{"row":')
   # Prepare a distinct corrupted request before recovery; its prefix must not be accepted.
   bad=rt/'runs'/'RUN_recovery_changed_ci';bad.mkdir()
   for name in ('request.json','control.json','INPUT_SHA256.json','events.jsonl'):
    shutil.copy2(folder/name,bad/name)
   changed=dict(request,threads=2 if request.get('threads',1)==1 else 1)
   (bad/'request.json').write_text(json.dumps(changed),encoding='utf-8')
   # Recover through the real HTTP endpoint; worker must reconstruct GRU hidden state.
   (folder/'control.json').write_text(json.dumps({'speed':'max','paused':False,'stop':False}),encoding='utf-8')
   assert local_api('/api/recover',{'id':folder.name})['status'] in ('queued','loading','running')
   resumed=until_status(folder.name);assert resumed['status']=='completed',resumed
   assert resumed['summary']['resumed_from_points']==len(saved),resumed['summary']
   recovered=prefix(folder/'events.jsonl');assert len(recovered)==64
   assert [x['row'] for x in recovered]==list(range(64))
   assert recovered[:len(saved)]==saved
   assert len(pd.read_csv(folder/'predictions.csv'))==64
   assert all(math.isclose(x['prediction'],y['prediction'],rel_tol=2e-5,abs_tol=1e-6) for x,y in zip(recovered,events))
   assert math.isclose(resumed['summary']['RMSE'],r['metrics']['RMSE'],rel_tol=2e-5,abs_tol=1e-6)
   assert local_api('/api/recover',{'id':bad.name})['status'] in ('queued','loading','running')
   rejected=until_status(bad.name);assert rejected['status']=='failed',rejected
   assert 'RESUME_INPUT_CHANGED' in rejected['failure']['error']
   assert prefix(bad/'events.jsonl')==saved
   print('PASS: real GRU worker process killed, torn checkpoint repaired, exact prefix and metrics preserved, changed input rejected',flush=True)
   print('PASS: real GRU remote CPU worker, independent authorization, duplicate submission, complete sequence, full-score metrics, Parquet and trajectory equality',flush=True)

   # Exercise the real local worker controls and recoverable deletion through HTTP.
   control_body=dict(request,hub_job=None,hub_intent=None,speed='0.1',sample_interval=1)
   local_run=local_api('/api/start',control_body)
   control_id=local_run['id'];control_dir=rt/'runs'/control_id
   for _ in range(150):
    if len(prefix(control_dir/'events.jsonl'))>=1:break
    state=local_api('/api/run?id='+control_id)
    if state['status'] in ('failed','interrupted'):raise AssertionError(state)
    time.sleep(.05)
   else:raise AssertionError('slow local run did not emit its first point')
   local_api('/api/control',{'id':control_id,'paused':True})
   for _ in range(80):
    state=local_api('/api/run?id='+control_id)
    if state['status']=='paused':break
    time.sleep(.05)
   assert state['status']=='paused',state
   frozen=len(prefix(control_dir/'events.jsonl'));time.sleep(.4)
   assert len(prefix(control_dir/'events.jsonl'))==frozen,'paused worker kept advancing'
   local_api('/api/control',{'id':control_id,'paused':False,'speed':'max'})
   finished=until_status(control_id);assert finished['status']=='completed',finished
   assert finished['summary']['processed']==64

   stop_body=dict(control_body,speed='0.1')
   stopped_run=local_api('/api/start',stop_body)
   stop_id=stopped_run['id'];stop_dir=rt/'runs'/stop_id
   for _ in range(150):
    if len(prefix(stop_dir/'events.jsonl'))>=1:break
    state=local_api('/api/run?id='+stop_id)
    if state['status'] in ('failed','interrupted'):raise AssertionError(state)
    time.sleep(.05)
   else:raise AssertionError('stop test run did not emit its first point')
   local_api('/api/control',{'id':stop_id,'stop':True,'paused':False})
   stopped=until_status(stop_id,terminal=('stopped','completed','failed'))
   assert stopped['status']=='stopped',stopped
   assert 1<=stopped['summary']['processed']<64,stopped['summary']
   deleted=local_api('/api/delete-run',{'id':stop_id})
   assert deleted['deleted']==stop_id and deleted['recoverable'] is True
   assert not stop_dir.exists() and (rt/deleted['archive']).is_dir()
   assert stop_id not in [x['id'] for x in local_api('/api/history')]
   print('PASS: local worker pause/resume, speed change, graceful stop, partial-result save and recoverable record deletion',flush=True)
  except BaseException:
   # Preserve bounded synthetic-run diagnostics before TemporaryDirectory removes
   # the evidence; never export checkpoint weights, input data or environment.
   diagnostic={}
   for folder in (rt/'runs').glob('RUN_*'):
    files={}
    for name in ('runtime.json','control.json','summary.json','failure.json','worker.log'):
     path=folder/name
     if path.is_file():files[name]=path.read_bytes()[-16384:].decode('utf-8','replace')
    diagnostic[folder.name]=files
   output=ROOT/'reports/remote-gru-failure.json';output.parent.mkdir(exist_ok=True)
   output.write_text(json.dumps({'synthetic_fixture_only':True,'runs':diagnostic},ensure_ascii=False,indent=2),encoding='utf-8')
   raise
  finally:
   server.shutdown();server.server_close();local.terminate()
   try:local.wait(timeout=10)
   except subprocess.TimeoutExpired:local.kill();local.wait()
if __name__=='__main__':test()
