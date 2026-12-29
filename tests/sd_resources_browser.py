"""Actual browser GRU and SD UI against an explicitly simulated device HTTP API."""
import hashlib,json,re,io,zipfile,csv,time,copy,os,base64
from pathlib import Path
from ui_navigation_support import click_control,reveal_control
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread,Event
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
BROWSER=os.environ.get('FLUX_SD_BROWSER','chromium')
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reports/sd-resources'/BROWSER;OUT.mkdir(parents=True,exist_ok=True)
DATA=('特征 A,特征 B,target,time\n'+''.join(f'{i/20},{i/40},{i},0\n' for i in range(40))).encode()
MODEL=b'\xef\xbb\xbf'+(ROOT/'runtime/site/demo/model.flux.json').read_bytes()
SCALER=b'\xef\xbb\xbf'+json.dumps({'offset':{'特征 A':0,'特征 B':0},'scale':{'特征 A':1,'特征 B':1}},ensure_ascii=False).encode()
FILES={'data':DATA,'model':MODEL,'scaler':SCALER}
BAD_MODEL=json.dumps({'format':'fluxscope.gru.fp32.v1','features':['x'],'tensors':{}}).encode()
def meta(key,kind,path):
 raw=FILES[key];return {'id':key,'kind':kind,'name':('测试序列.csv' if key=='data' else '测试模型.flux.json'),'path':path,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'metadata':{'experiment_id':'synthetic-sd-gru','task_profile':'soc'},**({'input_kind':'normalized'} if kind=='dataset' else {})}
CAT={'format':'fluxscope.sd.v1','generation':7,'resources':[meta('data','dataset','datasets/data.csv'),{**meta('model','model','models/model.flux.json'),'scaler_id':'scaler'},meta('scaler','scaler','scalers/scaler.json')]}
state={'reads':0,'bad_hash':False,'write_fail':False,'writes':[],'mounted':False,'mounts':0,'ejected':False,'slow':False,'bad_model':False,'catalog_delay':0,'busy_until':0,'busy_eject_calls':0,'eject_calls':0}
catalog_entered=Event()
def ready(page):
 expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false')
 expect(page.locator('#sdLoad')).to_be_enabled()

class Handler(SimpleHTTPRequestHandler):
 def translate_path(self,path):
  path=urlsplit(path).path
  if path.startswith('/fluxscope/'):return str(ROOT/'runtime/site'/path[len('/fluxscope/'):])
  return super().translate_path(path)
 def send(self,code,body,headers=None):
  if isinstance(body,dict):body=json.dumps(body,ensure_ascii=False).encode()
  if isinstance(body,str):body=body.encode()
  self.send_response(code)
  for k,v in (headers or {}).items():self.send_header(k,v)
  self.send_header('Content-Length',str(len(body)));self.end_headers()
  try:self.wfile.write(body)
  except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
 def do_GET(self):
  q=urlsplit(self.path)
  if q.path=='/api/sd/status':return self.send(200,{'mounted':state['mounted'],'ejected':state['ejected'],'busy':time.monotonic()<state['busy_until']})
  if q.path=='/api/sd/catalog':
   if parse_qs(q.query).get('catalog',[''])[0]:return self.send(404,'SD_CATALOG_MISSING')
   if state['ejected']:return self.send(409,'SD_EJECTED')
   if not state['mounted']:return self.send(409,'SD_NOT_MOUNTED')
   if state['catalog_delay']:
    delay=state['catalog_delay'];state['busy_until']=time.monotonic()+delay;catalog_entered.set();time.sleep(delay)
   catalog=copy.deepcopy(CAT)
   if state['bad_model']:catalog['resources'][1].update(bytes=len(BAD_MODEL),sha256=hashlib.sha256(BAD_MODEL).hexdigest())
   self.send(200,catalog)
  elif q.path=='/api/sd/blob':
   if state['ejected']:return self.send(409,'SD_EJECTED')
   state['reads']+=1;p=parse_qs(q.query)
   if p.get('generation')!=['7']:return self.send(409,'SD_CHANGED')
   key=p['id'][0];raw=BAD_MODEL if key=='model' and state['bad_model'] else FILES[key]
   if state['slow']:time.sleep(1)
   a,b=map(int,re.fullmatch(r'bytes=(\d+)-(\d+)',self.headers['Range']).groups())
   body=raw[a:b+1]
   if state['bad_hash']:body=bytes([body[0]^1])+body[1:]
   self.send(206,body,{'Content-Range':f'bytes {a}-{b}/{len(raw)}'})
  else:super().do_GET()
 def do_POST(self):
  n=int(self.headers.get('Content-Length','0'));body=self.rfile.read(n)
  if self.path=='/api/sd/results':
   if state['ejected']:return self.send(409,'SD_EJECTED')
   if state['write_fail']:return self.send(507,'SD_WRITE')
   digest=hashlib.sha256(body).hexdigest()
   if digest!=self.headers['X-Content-SHA256']:return self.send(400,'SD_RESULT_SIZE_OR_HASH')
   archive=zipfile.ZipFile(io.BytesIO(body));value=json.loads(archive.read('metadata.json'));value['predictions']=list(csv.DictReader(io.StringIO(archive.read('predictions.csv').decode())));value['summary']=json.loads(archive.read('summary.json'));state['writes'].append(value)
   self.send(200,{'ok':True,'sha256':digest,'bytes':len(body),'path':'/fluxscope/results/run-123-abcdef12.zip'})
  elif self.path=='/api/sd/eject':
   if time.monotonic()<state['busy_until']:
    state['busy_eject_calls']+=1;return self.send(409,'SD_BUSY')
   state['eject_calls']+=1;state['ejected']=True;state['mounted']=False;self.send(200,{'mounted':False})
  elif self.path=='/api/sd/remount':state['ejected']=False;state['mounted']=True;state['mounts']+=1;self.send(200,{'mounted':True})
  else:self.send(200,{'ok':True})
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
results=[]
try:
 with sync_playwright() as pw:
  browser=getattr(pw,BROWSER).launch()
  viewport={'width':int(os.environ.get('FLUX_SD_VIEWPORT_WIDTH','1440')),'height':900}
  context=browser.new_context(viewport=viewport)
  page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  url=f'http://127.0.0.1:{server.server_port}/fluxscope/'
  page.goto(url);page.wait_for_function("typeof S!=='undefined' && !!window.FluxSDBridge && !!document.getElementById('sdOpen') && !document.documentElement.classList.contains('workbench-loading')")
  click_control(page,'#sdOpen');ready(page)
  assert page.evaluate("async()=>{const r=await fetch(new URL('/api/sd/catalog?catalog=unknown',location.href).href);return r.status}")==404,'A legacy flat catalog must reject unknown page IDs'
  # Explicitly selecting neither resource must disable load; either single role remains supported.
  chosen_data=page.locator('#sdData').input_value();chosen_model=page.locator('#sdModel').input_value()
  page.select_option('#sdData','');page.select_option('#sdModel','');expect(page.locator('#sdLoad')).to_be_disabled()
  page.select_option('#sdData',chosen_data);expect(page.locator('#sdLoad')).to_be_enabled()
  page.select_option('#sdData','');page.select_option('#sdModel',chosen_model);expect(page.locator('#sdLoad')).to_be_enabled()
  page.select_option('#sdData',chosen_data);expect(page.locator('#sdLoad')).to_be_enabled()

  assert state['mounts']==1,'First open should recognize an uninitialized card once'
  for _ in range(3):page.click('#sdRefresh');ready(page)
  assert state['mounts']==1,'Refresh must not reinitialize SPI/card'
  assert page.locator('#sdHint,#sdAvailability,#sdSelection').count()==0
  page.click('#sdEject');expect(page.locator('#sdStatus')).to_contain_text('已弹出')
  expect(page.locator('#sdRefresh')).to_be_disabled();expect(page.locator('#sdLoad')).to_be_disabled()
  assert page.evaluate("async()=>{const r=await fetch(new URL('/api/sd/catalog',location.href).href);return r.status}")==409
  page.click('#sdClose');page.wait_for_function("!history.state?.fluxscopeNavigation?.dialogs?.length && !document.querySelector('dialog[open]')");page.reload();click_control(page,'#sdOpen')
  expect(page.locator('#sdStatus')).to_contain_text('已弹出');assert state['mounts']==1
  expect(page.locator('#sdRefresh')).to_be_disabled()
  page.click('#sdRemount');ready(page);assert state['mounts']==2
  # Another browser/device can eject the same card; a refresh must notice rather than remount.
  page.evaluate("async()=>await fetch(new URL('/api/sd/eject',location.href).href,{method:'POST'})")
  page.click('#sdRefresh');expect(page.locator('#sdStatus')).to_contain_text('已弹出')
  expect(page.locator('#sdRefresh')).to_be_disabled();assert state['mounts']==2
  page.click('#sdRemount');ready(page);assert state['mounts']==3
  for width in (320,375,680,768,1024,1440):
   page.set_viewport_size({'width':width,'height':900})
   page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
   assert page.locator('#sdDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
   for label in ('sdData','sdModel'):assert page.locator('label[for="'+label+'"]').count()==1
  for width in (375,1440):
   page.set_viewport_size({'width':width,'height':900})
   page.evaluate("document.documentElement.style.zoom='2'")
   page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
   assert page.locator('#sdDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
   page.evaluate("document.documentElement.style.zoom='1'")
  page.set_viewport_size({'width':1440,'height':900})
  page.screenshot(path=str(OUT/'resource-dialog.png'))
  if BROWSER=='chromium':print('SD_PREVIEW_RESOURCE:'+base64.b64encode(page.locator('#sdDialog').screenshot(type='jpeg',quality=65)).decode(),flush=True)
  page.click('#sdLoad');expect(page.locator('#sdDialog')).not_to_be_visible(timeout=30000)
  assert page.evaluate('S.catalog.datasets.filter(d=>d.source?.kind==="sd").length')==1
  assert page.evaluate('S.catalog.weights.filter(d=>d.source?.kind==="sd").length')==1
  first_reads=state['reads']
  click_control(page,'#sdOpen');ready(page)
  page.click('#sdLoad');expect(page.locator('#sdDialog')).not_to_be_visible(timeout=30000)
  assert state['reads']==first_reads,'Duplicate SD load downloaded the same files again'
  assert page.evaluate('S.catalog.datasets.filter(d=>d.source?.kind==="sd").length')==1
  reveal_control(page,'#trustedModel').check()
  page.evaluate("document.getElementById('speedRange').value='3';document.getElementById('speedRange').dispatchEvent(new Event('input'))")
  page.click('#startBtn')
  page.wait_for_function("S.summary?.status==='completed' && !S.active",timeout=30000)
  assert page.evaluate('S.points.length')==40
  points=page.evaluate('S.points.map(p=>p.prediction)')
  for width,height in ((1024,640),(1440,900)):
   page.set_viewport_size({'width':width,'height':height})
   page.wait_for_timeout(150)
   assert page.evaluate("(()=>{const plot=document.querySelector('.chart-card').getBoundingClientRect(),bar=document.getElementById('transport').getBoundingClientRect(),input=document.querySelector('.inputs-card').getBoundingClientRect();return bar.bottom<=plot.bottom+1&&input.top>=plot.bottom-1&&document.querySelector('.metric-grid').closest('.readout-card')!==null})()")
   if width==1440:assert page.evaluate("['.readout-card','.inputs-card','.metric-grid'].every(s=>document.querySelector(s).getBoundingClientRect().bottom<=innerHeight+1)")
  page.set_viewport_size({'width':1440,'height':900})
  # Independent Worker path: same file bytes, same kernel, real arithmetic.
  reference=page.evaluate("""async ({dataText,model}) => {
   const rows=dataText.trim().split('\\n').slice(1).map(s=>{const a=s.split(',');return {'特征 A':a[0],'特征 B':a[1]};});
   return await new Promise((resolve,reject)=>{let out=[];const w=new Worker('./gru-worker.js');
    w.onmessage=({data})=>{if(data.type==='points')out.push(...data.points.map(p=>p.prediction));if(data.type==='summary'){w.terminate();resolve(out);}if(data.type==='error')reject(Error(data.error));};
    w.postMessage({type:'start',request:{model,data:rows,speed:'max',sample_interval:1}});
   });
  }""",{'dataText':DATA.decode(),'model':json.loads(MODEL)})
  assert points==reference
  page.click('#openResults');page.click('#sdSaveResult');expect(page.locator('#sdSaved')).to_contain_text('/fluxscope/results/',timeout=30000)
  assert state['writes'][-1]['format']=='fluxscope.result.v1'
  assert len(state['writes'][-1]['predictions'])==40
  assert state['writes'][-1]['request']['source']['dataset']['kind']=='sd'
  assert state['writes'][-1]['request']['source']['weight']['scaler']['sha256']==hashlib.sha256(SCALER).hexdigest()
  page.screenshot(path=str(OUT/'result-saved.png'))
  if BROWSER=='chromium':
   page.evaluate("document.documentElement.dataset.theme='dark'")
   print('SD_PREVIEW_SAVE:'+base64.b64encode(page.locator('#sdDialog').screenshot(type='jpeg',quality=65)).decode(),flush=True)
   page.evaluate("document.documentElement.dataset.theme='light'")
  page.click('#sdEject');expect(page.locator('#sdStatus')).to_contain_text('可以取卡')
  assert state['ejected'];page.click('#sdClose')
  state['write_fail']=True
  page.click('#sdSaveResult');expect(page.locator('#sdStatus')).to_contain_text('已弹出');expect(page.locator('#sdSaveAgain')).to_be_disabled()
  page.click('#sdRemount');expect(page.locator('#sdStatus')).to_contain_text('已识别');page.click('#sdSaveAgain');expect(page.locator('#sdStatus')).to_contain_text('无法写入',timeout=30000)
  state['write_fail']=False;page.click('#sdClose')
  page.reload();page.wait_for_function("typeof S!=='undefined' && S.catalog?.weights.some(w=>w.source?.kind==='sd')")
  assert page.evaluate('S.catalog.datasets.filter(d=>d.source?.kind==="sd").length')==1
  results.append('SD load; dedup/cache; actual GRU parity; result/provenance; eject; write failure; persistence')
  bad=browser.new_context(viewport=viewport);tab=bad.new_page();state['bad_hash']=True
  tab.goto(url);click_control(tab,'#sdOpen');ready(tab)
  tab.click('#sdLoad');expect(tab.locator('#sdStatus')).to_contain_text('校验失败',timeout=30000)
  assert tab.evaluate('S.catalog.datasets.length')==0
  assert tab.evaluate('S.catalog.weights.length')==0
  state['bad_hash']=False
  tab.click('#sdLoad');expect(tab.locator('#sdDialog')).not_to_be_visible(timeout=30000)
  assert tab.evaluate('S.catalog.weights.length')==1
  results.append('corrupt transfer rejects registration; retry recovers')
  cancelled=browser.new_context(viewport=viewport);cancel=cancelled.new_page();cancel.goto(url);cancel.wait_for_selector('#sdOpen')
  click_control(cancel,'#sdOpen');ready(cancel)
  state['slow']=True;cancel.click('#sdLoad');cancel.click('#sdCancel')
  expect(cancel.locator('#sdStatus')).to_contain_text('取消',timeout=30000)
  expect(cancel.locator('#sdClose')).to_be_enabled(timeout=30000)
  assert cancel.evaluate('S.catalog.datasets.length+S.catalog.weights.length')==0
  state['slow']=False
  pending_context=browser.new_context(viewport=viewport);pending=pending_context.new_page();pending.goto(url);pending.wait_for_selector('#sdOpen')
  state['catalog_delay']=3;catalog_entered.clear();click_control(pending,'#sdOpen');assert catalog_entered.wait(3),'Catalog HTTP request did not enter device worker'
  pending.click('#sdCancel');expect(pending.locator('#sdStatus')).to_contain_text('仍在结束读取');expect(pending.locator('#sdClose')).to_be_enabled()
  state['catalog_delay']=0;previous_ejects=state['eject_calls'];previous_mounts=state['mounts']
  pending.click('#sdEject');expect(pending.locator('#sdStatus')).to_contain_text('SD 卡已弹出',timeout=10000)
  assert state['eject_calls']==previous_ejects+1 and state['busy_eject_calls']==0,'Eject was sent while device read still owned the card'
  expect(pending.locator('#sdRefresh')).to_be_disabled();pending.click('#sdClose');click_control(pending,'#sdOpen')
  expect(pending.locator('#sdStatus')).to_contain_text('已弹出');assert state['mounts']==previous_mounts,'Reopening remounted an explicitly ejected card'
  pending.click('#sdRemount');ready(pending);assert state['mounts']==previous_mounts+1
  state['busy_until']=time.monotonic()+10;pending.click('#sdRefresh');expect(pending.locator('#sdStatus')).to_contain_text('正在结束当前读写')
  pending.click('#sdCancel');expect(pending.locator('#sdClose')).to_be_enabled();expect(pending.locator('#sdStatus')).to_contain_text('仍在结束读取')
  state['busy_until']=0;pending_context.close()
  results.append('real HTTP: catalog cancellation reports device still busy; explicit eject waits then runs once; refresh stays ejected; remount is explicit; waiting can be cancelled')
  incompatible=browser.new_context(viewport=viewport);invalid=incompatible.new_page();state['bad_model']=True
  invalid.goto(url);invalid.wait_for_selector('#sdOpen');click_control(invalid,'#sdOpen')
  ready(invalid);invalid.click('#sdLoad')
  expect(invalid.locator('#sdStatus')).to_contain_text('隐藏维数',timeout=30000)
  assert invalid.evaluate('S.catalog.datasets.length+S.catalog.weights.length')==0
  state['bad_model']=False
  quota=browser.new_context(viewport=viewport);q=quota.new_page();q.goto(url);q.wait_for_selector('#sdOpen')
  q.evaluate("() => {window.sdPutCount=0;window.originalPut=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(){if(this.name==='resources'&&++sdPutCount===2)throw new DOMException('quota','QuotaExceededError');return originalPut.apply(this,arguments)};}")
  click_control(q,'#sdOpen');ready(q);q.click('#sdLoad')
  expect(q.locator('#sdStatus')).to_contain_text('浏览器空间不足',timeout=30000)
  assert q.evaluate('S.catalog.datasets.length+S.catalog.weights.length')==0
  assert q.evaluate("""async()=>await new Promise((resolve,reject)=>{
   const request=indexedDB.open('FluxScope-browser');
   request.onsuccess=()=>{const db=request.result,tx=db.transaction('resources','readonly'),count=tx.objectStore('resources').count();count.onsuccess=()=>{db.close();resolve(count.result)};count.onerror=()=>reject(count.error)};
   request.onerror=()=>reject(request.error);
  })""")==0
  q.evaluate("() => {IDBObjectStore.prototype.put=originalPut;}")
  q.click('#sdLoad');expect(q.locator('#sdDialog')).not_to_be_visible(timeout=30000)
  results.append('cancel leaves no partial resources; incompatible model and quota failure rejected; retry recovers; BOM model/scaler supported')
  assert not errors,errors
  browser.close()
finally:server.shutdown();server.server_close()
(OUT/'result.json').write_text(json.dumps({'environment':BROWSER+' + simulated SD HTTP; actual browser GRU','checks':results,'hardware_verified':False},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS',results)
