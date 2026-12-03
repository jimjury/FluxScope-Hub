"""Real CPU GRU worker on synthetic data, through authenticated HTTP gateway."""
import json,sys,tempfile,shutil,subprocess,time,threading,urllib.request,urllib.error,hashlib,math,os,ssl
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'runtime')]
from share_vm import ReadServer,index
from prepare_cache import prepare
from remote_compute import RemoteCompute
from models.network import Network
import torch,pandas as pd
torch.set_num_threads(1)

def test():
 huawei='--huawei' in sys.argv
 with tempfile.TemporaryDirectory() as d:
  temp=Path(d);rt=temp/'runtime';shutil.copytree(ROOT/'runtime',rt,ignore=shutil.ignore_patterns('library','runs','Archive','reports','__pycache__'))
  code=ROOT/'runtime' if huawei else rt
  lib=rt/'library';lib.mkdir(exist_ok=True);w=lib/'sample.pt';data=lib/'sample.csv'
  torch.manual_seed(42);torch.save({'model':Network(input_dim=3,hidden=8,bottleneck=4,projection=6,head_dim=5).state_dict()},w)
  pd.DataFrame({'V':[.2+i/200 for i in range(64)],'I':[.4]*64,'T':[.5]*64,'SOC':[1-i/100 for i in range(64)]}).to_csv(data,index=False)
  wh=hashlib.sha256(w.read_bytes()).hexdigest()
  raw={'models':[{'id':'m','name':'GRU','architecture':'GRU','adapter':'builtin','features':['V','I','T'],'output_factor':100}], 'weights':[{'id':'w','name':'test','model_id':'m','path':'library/sample.pt','sha256':wh,'warmup':31}], 'datasets':[{'id':'d','name':'test','kind':'normalized','path':'library/sample.csv','columns':['V','I','T','SOC'],'rows':64,'target':'SOC','target_factor':100}]}
  (rt/'config'/'catalog.json').write_text(json.dumps(raw))
  prepare(rt);cat,blobs=index(rt);assert 'parquet' in cat['datasets'][0]['files']
  assert pd.read_csv(data).shape==pd.read_parquet(blobs[cat['datasets'][0]['files']['parquet']['sha256']][0]).shape
  token='a'*40;ct='b'*40;tp=temp/'compute-token.txt';tp.write_text(ct)
  if huawei:
   sys.path.insert(0,str(ROOT/'huawei'));from gateway import TLSReadServer,context
   cert=temp/'cert.pem';key=temp/'key.pem'
   subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   server=TLSReadServer(('127.0.0.1',0),token,(cat,blobs),context(cert,key),None)
  else:server=ReadServer(('127.0.0.1',0),token,(cat,blobs))
  server.compute=RemoteCompute(rt,cat,tp,interpreter=sys.executable if huawei else None,port=18879 if huawei else None)
  th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
  env=os.environ.copy()
  if huawei:env['FLUXSCOPE_DATA_ROOT']=str(rt)
  local=subprocess.Popen([sys.executable,str(code/'main.py'),'serve','--no-browser','--port','18879' if huawei else '8879'],cwd=rt,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),*([urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert)))] if huawei else []))
  def post(body,auth=token):
   request=urllib.request.Request(('https' if huawei else 'http')+'://127.0.0.1:'+str(server.server_port)+'/api/jobs',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+auth,'Content-Type':'application/json'})
   with opener.open(request,timeout=25) as f:return json.load(f)
  try:
   for _ in range(80):
    if local.poll() is not None:raise RuntimeError('Local service stopped')
    try:
     with opener.open('http://127.0.0.1:'+('18879' if huawei else '8879')+'/api/bootstrap',timeout=1):break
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
   query={'action':'status','job':body['job'],'compute_token':ct}
   for _ in range(100):
    result=post(query)
    if result['status'] in ('completed','failed','interrupted'):break
    time.sleep(.3)
   assert result['status']=='completed',result
   r=post(dict(query,action='result'));assert r['full_rows']==64 and len(r['points'])==64
   assert r['metrics']['scored']==33 and math.isfinite(r['metrics']['RMSE'])
   assert r['full_available'] is True and len(r['result_version'])==64
   server.compute=RemoteCompute(rt,cat,tp,interpreter=sys.executable if huawei else None,port=18879 if huawei else None)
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
   print(('Huawei HTTPS / split data root · ' if huawei else '')+'PASS: real GRU remote CPU worker, independent authorization, duplicate submission, complete sequence, full-score metrics, Parquet and trajectory equality',flush=True)
  finally:
   server.shutdown();server.server_close();local.terminate()
   try:local.wait(timeout=10)
   except subprocess.TimeoutExpired:local.kill();local.wait()
if __name__=='__main__':test()
