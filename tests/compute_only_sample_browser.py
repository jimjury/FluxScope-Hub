"""Single compute token, sampled studio, preserved token and local result selection."""
from pathlib import Path
from ui_navigation_support import click_control,set_playback_speed
from browser_navigation import wait_for_saved_run
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];origin='http://hub.test'
count=7296;model={'id':'m','original_id':'m','name':'Cloud GRU','architecture':'GRU','features':['V','I','T'],'signature':'s','output_factor':100}
groups={'models':[model],'weights':[{'id':'w','name':'Cloud weight','model_id':'m','model_signature':'s','warmup':31}],'datasets':[{'id':'d','name':'Cloud data','kind':'normalized','columns':['V','I','T','SOC'],'rows':count,'target':'SOC'}]}
rt={'total':count,'features':model['features'],'outputs':[{'id':'prediction','label':'SOC','factor':100,'unit':'%'}]}
summary={'status':'completed','processed':count,'RMSE':1,'MAE':1,'scored':count-31,'inference_mean_ms':.1}
actions=[];errors=[];submitted=[]
with sync_playwright() as pw:
 browser=pw.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 def route(r):
  path=urlsplit(r.request.url).path
  if path=='/api/device/status':return r.fulfill(json={'cloud_url':'https://pc.test','cloud':False,'busy':False,'server_count':2})
  if path=='/api/device/servers':return r.fulfill(json={'count':2,'items':[{'name':'PC','url':'https://pc.test','active':True},{'name':'Backup','url':'https://backup.test','active':False}]})
  if path=='/api/session/heartbeat':return r.fulfill(json={})
  if path=='/api/hub/jobs':
   body=r.request.post_data_json;a=body['action'];j=body['job'];actions.append(a)
   assert r.request.headers.get('x-flux-server')=='https://pc.test', 'job must stay bound to original node'
   assert body['compute_only'] is True and body['compute_token']=='compute-token'
   if a=='catalog':return r.fulfill(json={'bulk':True,'items':groups[body['group']]})
   if a=='start':submitted.append(j);return r.fulfill(json={'status':'accepted','job':j})
   if a=='status':return r.fulfill(json={'status':'completed','processed':count,'total':count})
   if a=='result':return r.fulfill(json={'status':'completed','full_rows':count,'warmup':31,'chart_stride':7,'outputs':rt['outputs'],'features':model['features'],'points':[[0,0,100,99,0,.2,.3],[7295,7295,10,9,1,.2,.3]],'metrics':summary,'full_available':True,'compact_full':True,'sample_available':True,'result_version':'v1'})
   if a=='sample':
    stride=body['stride'];assert stride==20
    indexes=list(range(0,count,stride))
    if indexes[-1]!=count-1:indexes.append(count-1)
    points=[{'row':i,'time':i,'prediction':100-i/100,'truth':99-i/100,'error':1,'is_scored':i>=31,'features':[i/10000,.2,.3],'inference_ms':.1,'memory_MiB':30,'memory_peak_MiB':31} for i in indexes]
    record={'id':'RUN_remote_'+j,'status':'completed','runtime':rt,'summary':summary,'request':{'model':model,'model_id':'m','weight_id':'w','dataset_id':'d','warmup':31,'input_kind':'normalized','targets':{'prediction':{'column':'SOC','factor':100}}},'remote_source':{'model':'Cloud GRU','weight':'Cloud weight','dataset':'Cloud data'}}
    return r.fulfill(json={'job':j,'result_version':'v1','status':'completed','total':count,'stride':stride,'points':points,'record':record})
   raise AssertionError(a)
  if path.startswith('/api/'):raise AssertionError('unexpected network route '+path)
  if path.startswith('/fluxscope/'):file=ROOT/'runtime/site'/(path[len('/fluxscope/'):] or 'index.html')
  else:file=ROOT/'web/portal'/path.lstrip('/')
  if not file.is_file():return r.fulfill(status=404)
  return r.fulfill(body=file.read_bytes(),content_type={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'}.get(file.suffix,'text/plain'))
 page.route(origin+'/**',route);page.goto(origin+'/compute.html');page.locator('#compute-token').fill('compute-token');page.locator('#connect-compute').click()
 expect(page.locator('#start')).to_be_enabled()
 expect(page.locator('#node-select option')).to_have_count(2)
 expect(page.locator('#node-select')).to_have_value('https://pc.test')
 page.reload();expect(page.locator('#compute-token')).to_have_value('compute-token');expect(page.locator('#start')).to_be_enabled()
 page.locator('#start').click();expect(page.locator('#open-sample')).to_be_enabled(timeout=20000)
 page.locator('#display-stride').select_option('20');page.locator('#open-sample').click()
 wait_for_saved_run(page,origin=origin,expected_run='RUN_remote_'+submitted[0]+'_sample_20',timeout=30000);page.wait_for_function('S.points.length===366 && S.summary?.processed===7296',timeout=30000)
 expect(page.locator('#remoteRunSource')).to_contain_text('每 20 点展示')
 assert page.evaluate('S.points.at(-1).row')==7295 and page.evaluate('S.summary.RMSE')==1
 assert page.locator('#remoteRunSelect').input_value().endswith('_sample_20')
 assert actions.count('start')==1 and 'full' not in actions
 with page.expect_download() as dl:page.locator('#downloadCsv').evaluate('b=>b.click()')
 assert 'display_sample_stride' in dl.value.path().read_text(encoding='utf-8-sig').splitlines()[0]
 # Full server metrics stay unchanged during sampled local replay.
 set_playback_speed(page,'2')
 expect(page.locator('#startBtn')).to_contain_text('回放云端结果')
 page.locator('#startBtn').click();page.wait_for_function('S.replay && S.points.length>0 && S.points.length<S.remoteData.length')
 page.locator('#pauseBtn').click();page.wait_for_function('S.paused')
 frozen=page.evaluate('S.points.length');page.wait_for_timeout(200);assert page.evaluate('S.points.length')==frozen
 set_playback_speed(page,'6');page.locator('#pauseBtn').click();page.wait_for_function('!S.active && S.points.length===366',timeout=20000)
 assert page.evaluate('S.summary.RMSE')==1 and page.evaluate('S.summary.processed')==7296
 page.locator('#startBtn').click();page.wait_for_function('!!S.replay');page.locator('#stopBtn').click();page.wait_for_function('!S.active && S.points.length===366')
 click_control(page,'#remoteDelete');expect(page.locator('#remoteRunSelect option')).to_have_count(1)
 page.reload();expect(page.locator('#remoteRunSelect option')).to_have_count(1)
 assert actions.count('start')==1 and 'full' not in actions
 page.goto(origin+'/compute.html');expect(page.locator('#compute-token')).to_have_value('compute-token');expect(page.locator('#start')).to_be_enabled();page.locator('#forget-compute').click();expect(page.locator('#compute-token')).to_have_value('')
 assert not errors,errors
 browser.close()
 print('PASS: compute-only authorization, remembered token, exact sample, full metrics and history selection')
