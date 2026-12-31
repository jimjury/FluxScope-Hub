"""Remote full transfer to the actual shared studio, over PC and simulated device transport."""
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from browser_navigation import wait_for_saved_run
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
m={'id':'m','name':'Cloud GRU','architecture':'GRU','features':['V','I','T'],'signature':'s','original_id':'m','output_factor':100}
groups={'models':[m],'weights':[{'id':'w','name':'Cloud weight','model_id':'m','model_signature':'s','warmup':31}],'datasets':[{'id':'d','name':'Cloud data','kind':'normalized','columns':['V','I','T','SOC'],'rows':13788,'target':'SOC'}]}
count=13788;points=[{'row':i,'time':i,'prediction':100-i/30,'truth':99-i/30,'error':1,'is_scored':i>=31,'features':[i/3000,.2,.3],'inference_ms':.1,'memory_MiB':30,'memory_peak_MiB':31} for i in range(count)]
runtime={'total':count,'features':m['features'],'outputs':[{'id':'prediction','label':'SOC','factor':100,'unit':'%'}]}
summary={'status':'completed','processed':count,'RMSE':1,'MAE':1,'scored':count-31,'inference_mean_ms':.1,'inference_total_seconds':.13788,'replay_wall_seconds':1,'memory_peak_MiB':31}
with sync_playwright() as pw:
 browser=pw.chromium.launch()
 for origin,direct in [('https://pc.test',True),('http://hub.test',False)]:
  page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[];offsets=[];state={'reentered':False,'start':0,'upload':[]};page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
  def route(r):
   u=urlsplit(r.request.url);path=u.path
   if path=='/api/device/status':return r.fulfill(json={'cloud_url':'https://pc.test','busy':False})
   if path=='/api/session/heartbeat':return r.fulfill(json={})
   if path.endswith('/resources') and path.startswith('/api/'):
    if direct:assert r.request.headers.get('authorization')=='Bearer read-token'
    q=parse_qs(u.query);g=q['group'][0];return r.fulfill(json={'bulk':True,'items':groups[g]})
   if path.endswith('/jobs') and path.startswith('/api/'):
    body=r.request.post_data_json;j=body['job'];a=body['action'];assert body['compute_token']=='compute-token'
    if direct:assert r.request.headers.get('authorization')=='Bearer read-token'
    if a=='upload':
     import base64
     state['upload'].append(base64.b64decode(body['chunk']));return r.fulfill(json={'job':j,'next_offset':body['offset']+len(state['upload'][-1]),'total':body['total']})
    if a=='start':
     state.setdefault('job',j);state['start']+=1
     if not direct:assert body['data']=='upload' and body['normalized'] and body['upload_target']=='SOC' and body['upload_factor']==100
     return r.fulfill(json={'status':'accepted','job':j})
    if a=='status':return r.fulfill(json={'status':'completed','processed':count,'total':count})
    if a=='result':return r.fulfill(json={'status':'completed','full_rows':count,'warmup':31,'chart_stride':3,'outputs':runtime['outputs'],'features':m['features'],'points':[[0,0,100,99,0,.2,.3],[13787,13787,100-13787/30,99-13787/30,13787/3000,.2,.3]],'metrics':summary,'full_available':True,'compact_full':True,'result_version':'v1'})
    if a=='full':
     n=body['offset'];size=body['page_size'];offsets.append(n)
     if n==0 and offsets.count(0)==1:return r.fulfill(status=429,body='busy')
     if not direct and n==512 and not state['reentered']:return r.fulfill(status=400,body='simulated interrupted result')
     if direct and n==2048 and size==2048:return r.fulfill(status=504,body='simulated timeout')
     keys=list(points[0]);rows=[[ (1<<len(keys))-1,*[p[k] for k in keys]] for p in points[n:n+size]];result={'job':j,'status':'completed','offset':n,'next_offset':min(n+size,count),'total':count,'encoding':'rows-v1','keys':keys,'rows':rows,'result_version':'v1'}
     if n==0:result['record']={'id':'RUN_remote_'+j,'status':'completed','runtime':runtime,'summary':summary,'request':{'model':m,'model_id':'m','weight_id':'w','dataset_id':'d','warmup':31,'input_kind':'normalized','targets':{'prediction':{'column':'SOC','factor':100}}},'remote_source':{'model':'Cloud GRU','weight':'Cloud weight','dataset':'Cloud data'}}
     return r.fulfill(json=result)
   if path.startswith('/fluxscope/'):
    file=ROOT/'runtime/site'/(path[len('/fluxscope/'):] or 'index.html')
   else:file=ROOT/'web/portal'/(path.lstrip('/') or 'index.html')
   if not file.is_file():return r.fulfill(status=404)
   mime={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'}.get(file.suffix,'text/plain')
   return r.fulfill(body=file.read_bytes(),content_type=mime)
  page.route(origin+'/**',route);page.goto(origin+'/compute.html')
  if direct:page.locator('#read-token').fill('read-token');page.locator('#auth-load').click()
  expect(page.locator('#start')).to_be_enabled();page.locator('#compute-token').fill('compute-token')
  if not direct:
   page.locator('#upload-panel summary').click();page.locator('#use-upload').check();page.locator('#upload-file').set_input_files({'name':'local.csv','mimeType':'text/csv','buffer':b'V,I,T,SOC\n0.1,0.2,0.3,1\n'});page.locator('#upload-confirm').check();page.locator('#upload-target').fill('SOC');page.locator('#upload-factor').fill('100')
  page.locator('#start').click()
  if not direct:
   expect(page.locator('#full-progress')).to_contain_text('HTTP 400',timeout=45000)
   assert offsets==[0,0,512],offsets
   assert b''.join(state['upload'])==b'V,I,T,SOC\n0.1,0.2,0.3,1\n'
   job=page.locator('#job-id').input_value();state['reentered']=True
   page.goto(origin+'/');page.goto(origin+'/compute.html')
   expect(page.locator('#job-id')).to_have_value(job);page.locator('#compute-token').fill('compute-token');page.locator('#resume').click()
  wait_for_saved_run(page,origin=origin,expected_run='RUN_remote_'+state['job'],timeout=90000)
  page.wait_for_function('S.points.length===13788 && S.summary?.scored===13757',timeout=90000)
  expect(page.locator('#transportTitle')).to_have_text('推理完成')
  expect(page.locator('#remoteRunSource')).to_contain_text('Cloud weight')
  for width in (320,375,680,768,1024,1440):
   page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(100)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),('loaded',width)
   assert page.locator('.card').evaluate_all('items=>items.every(e=>e.scrollWidth<=e.clientWidth+1)'),('card',width)
  page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_timeout(100)
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),('zoom',200)
  page.evaluate("document.documentElement.style.zoom=''");page.set_viewport_size({'width':375,'height':812});page.wait_for_timeout(100)
  out=ROOT/'reports/android-mobile';out.mkdir(parents=True,exist_ok=True)
  page.screenshot(path=str(out/('studio-'+('direct' if direct else 'device')+'.png')),full_page=True)
  page.set_viewport_size({'width':1440,'height':1000})

  expect(page.locator('#connection')).to_contain_text('云端推理结果')
  assert page.evaluate('S.points[2048].features[0]')==points[2048]['features'][0]
  if direct:assert offsets==[0,0,2048,2048,*range(2048,count,1024)],offsets
  else:assert offsets==[0,0,512,*range(512,count,512)],offsets
  assert state['start']==1
  with page.expect_download() as dl:page.locator('#downloadCsv').evaluate('b=>b.click()')
  assert len(dl.value.path().read_text(encoding='utf-8-sig').splitlines())==count+1
  page.reload();page.wait_for_function('S.points.length===13788',timeout=90000)
  before=list(offsets);page.goto(origin+'/compute.html');page.locator('#open-local').click();wait_for_saved_run(page,origin=origin,expected_run='RUN_remote_'+state['job'],timeout=15000);page.wait_for_function('S.points.length===13788',timeout=30000);assert offsets==before
  assert page.locator('#remoteRunSelect').input_value().startswith('RUN_remote_')
  set_playback_speed(page,'6');expect(page.locator('#startBtn')).to_contain_text('回放云端结果')
  page.locator('#startBtn').click();page.wait_for_function('S.replay && S.points.length>0 && S.points.length<S.remoteData.length')
  page.locator('#pauseBtn').click();page.wait_for_function('S.paused');frozen=page.evaluate('S.points.length');page.wait_for_timeout(200);assert page.evaluate('S.points.length')==frozen
  page.locator('#pauseBtn').click();page.wait_for_function('!S.active && S.points.length===13788',timeout=20000);assert offsets==before
  click_control(page,'#remoteLocal');expect(page.locator('#startBtn')).to_contain_text('执行推理');assert page.evaluate('S.remoteData===null')
  page.locator('#remoteRunSelect').select_option(index=1);page.wait_for_function('S.points.length===13788');click_control(page,'#remoteDelete');expect(page.locator('#remoteRunSelect option')).to_have_count(1);assert offsets==before
  for width in (320,375,680,768,1024,1440):
   page.set_viewport_size({'width':width,'height':900})
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,page.evaluate('document.documentElement.scrollWidth'))
  assert not errors,errors
  page.close()
 browser.close()
 print('PASS: full 13788-point cloud result, actual shared studio, original features, metrics, CSV, persisted reload, both connection modes')
