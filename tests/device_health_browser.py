"""Browser simulation of the embedded device health page; not ESP32 hardware."""
from pathlib import Path
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
import json
from urllib.parse import parse_qs
ROOT=Path(__file__).resolve().parents[1]
origin='http://hub.test'
out=ROOT/'reports/ota-diagnostics-browser'/os.environ.get('DEVICE_BROWSER','chromium');out.mkdir(parents=True,exist_ok=True)
commit='a'*40
state={'version':'1.2.1','sha':'b'*40,'phase':'idle','reads':0,'starts':0,'saved':[],'addresses':[],'active':0,'fail_update':True,'trust_ready':True}
trace={'schema':1,'available':True,'firmware_version':'1.2.29','firmware_commit':'c'*40,'operation':2,'total_requests':2,'capacity':16,'requests':[
 {'sequence':1,'operation':2,'action':'install','source':'mirror','file':'web','destination':'mirror','cause':'dns','attempt':1,'http_status':0,'error':28674,'error_name':'ESP_ERR_HTTP_CONNECT','socket_errno':0,'tls_error':32769,'tls_code':0,'tls_flags':0,'received_bytes':0,'expected_bytes':1219929,'elapsed_ms':5000,'redirects':0},
 {'sequence':2,'operation':2,'action':'install','source':'release','file':'web','destination':'github-cdn','cause':'tls','attempt':1,'http_status':302,'error':28674,'error_name':'ESP_ERR_HTTP_CONNECT','socket_errno':0,'tls_error':32794,'tls_code':-9984,'tls_flags':8,'received_bytes':0,'expected_bytes':1219929,'elapsed_ms':6000,'redirects':1,'token':'trace-secret','url':'https://private-mirror.invalid/?token=trace-secret','headers':{'Authorization':'trace-secret'}}]}
for record in trace['requests']:record['response_seen']=record['http_status']>0
trace.update(current_target_version='1.2.30',current_target_commit='d'*40,timebase='boot-monotonic-ms')
storage={'schema':1,'available':True,'active':False,'failed':True,'slot':'b','stage':'write','failed_stage':'write','file':'fluxscope/index.html','error':-1,'sys_errno':28,'spiffs_error':-10001,'spiffs_error_name':'SPIFFS_ERR_FULL','spiffs_operation':'write','quick_gc_reclaimed':18,'failure_space':{'valid':True,'free_pages':33,'deleted_pages':22220,'internal_largest':80000,'token':'storage-secret'},'token':'storage-secret','url':'https://private-storage.invalid'}
nodes=[{'id':0,'name':'PC','url':'https://pc.test','active':True,'has_token':True}]
storage.update(legacy_files_removed=149,legacy_bytes_removed=2743887,legacy_files_kept=2,reuse_attempted=True,slot_reused=True,reused_files=153,reused_bytes=2700000,reuse_check_ms=4000)
app_storage={"schema":1,"available":True,"active":False,"verified":True,"bytes":1465296,"written":1465296,"buffer_bytes":16384,"write_calls":90,"prepare_ms":100,"write_ms":1000,"hash_ms":50,"password":"app-private-secret","url":"https://app-private.invalid"}
with sync_playwright() as pw:
 browser=getattr(pw,os.environ.get('DEVICE_BROWSER','chromium')).launch()
 page=browser.new_page(accept_downloads=True)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 dialogs={'accept':False}
 held_trace_routes=[]
 page.on('dialog',lambda d:d.accept() if dialogs['accept'] else d.dismiss())
 def route(r):
  path=urlsplit(r.request.url).path
  if path=='/health.html':
   return r.fulfill(body=(ROOT/'firmware/main/health.html').read_bytes(),content_type='text/html')
  if path=='/api/device/status':
   return r.fulfill(json={'version':state['version'],'build_sha':state['sha'],'usb_profile':'rndis','device_id':'CC68C7820BD8-1234567890ABCDEF','wifi':True,'cloud':False})
  if path=='/api/device/diagnostics':
   return r.fulfill(json={'heap_free':123456,'heap_min':80000,'psram_free':7000000,'flash_bytes':16777216,'spiffs_total':9000000,'spiffs_used':800000,'ota_supported':True,'ota_slot_bytes':3145728,'clock_ready':True,'wifi_ip':'192.0.2.44','device_id':'private-device-id','wifi':True,'reset_reason':1,'password':'must-not-export','ota_http':trace,'web_storage':storage,'app_storage':app_storage})
  if path=='/api/device/servers':
   if r.request.method=='POST':
    body=r.request.post_data_json;state['saved'].append(body)
    if body['action']=='save':
     i=len(nodes) if body['id'] is None else body['id']
     item={'id':i,'name':body['name'],'url':body['url'],'has_token':False}
     if i==len(nodes):nodes.append(item)
     else:nodes[i]=item
     state['active']=i
    elif body['action']=='select':state['active']=body['id']
    elif body['action']=='delete':
     nodes.pop(body['id'])
     for i,n in enumerate(nodes):n['id']=i
     state['active']=0 if nodes else -1
    else:raise AssertionError(body)
    return r.fulfill(json={'ok':True})
   return r.fulfill(json={'items':[dict(n,active=n['id']==state['active']) for n in nodes],'active':state['active'],'count':len(nodes)})
  if path=='/api/device/ota/check':
   state['phase']='available';return r.fulfill(json={'state':'checking'})
  if path=='/api/device/ota/start':
   assert r.request.post_data_json=={'version':'1.2.2','commit':commit}
   state['starts']+=1;state['reads']=0;state['phase']='failed' if state['fail_update'] else 'staging-web'
   return r.fulfill(json={'state':'staging-web'},status=202)
  if path=='/api/device/ota/status':
   details=parse_qs(urlsplit(r.request.url).query).get('trace')==['1']
   state['trace_reads']=state.get('trace_reads',0)+int(details)
   if details and state.get('trace_http_error'):return r.fulfill(status=503,json={'error':'fixture unavailable'})
   if details and state.get('hold_trace'):held_trace_routes.append(r);return
   phase=state['phase']
   if state.get('long_update'):
    state['long_reads']=state.get('long_reads',0)+1;phase='writing-web'
    if state['long_reads']>=state['long_update']:
     state.update(version='1.2.2',sha=commit,phase='confirmed',long_update=0);phase='confirmed'
   if phase=='staging-web':
    state['reads']+=1
    # The two status requests can straddle a reboot. Return a confirmed OTA state
    # before device status has caught up; the browser must keep verifying.
    if state['reads'] in (2,3):phase='writing-web'
    if state['reads']>=4:
     state.update(version='1.2.2',sha=commit,phase='confirmed');phase='confirmed'
   payload={'state':phase,'current_version':state['version'],'latest_version':'1.2.2','source':'云端镜像','commit':commit,'size':2000000,'web_size':720000,'progress':100 if phase=='confirmed' else 30 if phase in ('staging-web','writing-web') else 0,'phase_seconds':73,'busy':phase in ('staging-web','writing-web'),'pending_verify':False,'ota_supported':True,'ota_trust_ready':state['trust_ready'],'error':'模拟网页哈希不匹配' if phase=='failed' else '', 'ota_http_requests':trace['total_requests'],'ota_http_operation':trace['operation']}
   if state.get('returned_old_idle'):payload['latest_version']=''
   if details:payload['ota_http']=trace
   return r.fulfill(json=payload)
  if path=='/api/mobile/reset':
   state['mobile_reset_calls']=state.get('mobile_reset_calls',0)+1
   return r.fulfill(json={'ok':True}) if state.get('usb_reset') else r.fulfill(status=403,body='USB interface only')
  if path=='/api/device/address':
   state['addresses'].append(r.request.post_data_json);return r.fulfill(json={'ok':True})
  raise AssertionError('Unexpected route '+path)
 page.route(origin+'/**',route)

 def reveal_health(selector):
      target=page.locator(selector)
      panel=target.evaluate("e=>e.closest('[role=tabpanel]')?.id||''")
      if panel and not page.locator('#'+panel).is_visible():page.locator('[role=tab][aria-controls="'+panel+'"]').click()
      return target

 def assert_health_layout(width):
     reveal_health('#subnet')
     page.set_viewport_size({'width':width,'height':1000})
     page.wait_for_timeout(40)
     m=page.evaluate("""() => {
       const version=document.querySelector('#device-version');
       const card=version.closest('.card');
       const backup=document.querySelector('#backup-usb');
       const group=backup.querySelector('.health-actions');
       const buttons=[...group.querySelectorAll('button')].map(x=>x.getBoundingClientRect());
       const a=buttons[0],b=buttons[1];
       const separated=(b.left-a.right>=8)||(a.left-b.right>=8)||(b.top-a.bottom>=8)||(a.top-b.bottom>=8);
       const cs=getComputedStyle(group),vr=version.getBoundingClientRect(),cr=card.getBoundingClientRect();
       const br=backup.getBoundingClientRect();
       // Gecko can return 1000.0000305 for a 1000px boundary. Normalize only
       // float noise, to a grid much finer than a browser's 1/64px layout unit.
       const inside=(x,m)=>Math.round(x.left*1024)>=Math.round(m.left*1024)&&Math.round(x.right*1024)<=Math.round(m.right*1024);
       return {
         pageOverflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
         cardOverflow:card.scrollWidth-card.clientWidth,
         versionInside:vr.left>=cr.left&&vr.right<=cr.right,
        deviceIdInside:inside(document.querySelector('#device-id').getBoundingClientRect(),document.querySelector('main').getBoundingClientRect()),
         deviceIdRejectsLayoutUnitOverflow:!inside({left:24,right:1000+1/64},{left:24,right:1000}),
         deviceIdBounds:(()=>{const x=document.querySelector('#device-id').getBoundingClientRect(),m=document.querySelector('main').getBoundingClientRect();return {left:x.left,right:x.right,parentLeft:m.left,parentRight:m.right,dpr:devicePixelRatio}})(),
         versionEllipsis:getComputedStyle(version).overflow==='hidden'&&getComputedStyle(version).textOverflow==='ellipsis',
         versionTitle:version.title,
         actionGap:parseFloat(cs.gap)||0,
         actionMargin:parseFloat(cs.marginTop)||0,
         bottomPadding:parseFloat(getComputedStyle(backup).paddingBottom)||0,
         bottomGap:br.bottom-Math.max(a.bottom,b.bottom),
         buttonsSeparated:separated,
         subnetLabel:document.querySelector('label[for="subnet"]')?.textContent||''
       };
     }""")
     assert page.locator('.icon-label-button svg').count()==4
     assert page.locator('.icon-label-button svg').evaluate_all('es=>es.every(e=>{let r=e.getBoundingClientRect();return r.width===16&&r.height===16})')
     assert m['pageOverflow']<=1, f"{width}px page horizontal overflow: {m}"
     assert m['cardOverflow']<=1, f"{width}px device card overflow: {m}"
     if not m['deviceIdInside']:page.screenshot(path=str(out/('failed-device-id-'+str(width)+'.png')),full_page=True)
     assert m['deviceIdInside'], f"{width}px device ID bounds: {m}"
     assert m['deviceIdRejectsLayoutUnitOverflow'],'coordinate normalization must still reject a real layout-unit overflow'
     assert m['versionInside'] and m['versionEllipsis'], f"{width}px version label bounds: {m}"
     assert m['versionTitle']=='完整提交：'+state['sha'], f"{width}px full SHA not accessible: {m}"
     assert m['actionGap']>=8 and m['actionMargin']>=12, f"{width}px action spacing: {m}"
     assert m['bottomPadding']>=16 and m['bottomGap']>=16, f"{width}px card bottom spacing: {m}"
     assert m['buttonsSeparated'], f"{width}px action buttons overlap: {m}"
     assert '备用网段号' in m['subnetLabel'], f"{width}px subnet input label missing: {m}"

 page.goto(origin+'/health.html')
 expect(page.locator('#wifi-address')).to_have_attribute('href','http://192.0.2.44/mobile.html')
 assert page.locator('#wifi-address').evaluate("e=>getComputedStyle(e).overflowWrap==='anywhere'")
 expect(page.locator('#device-version')).to_have_text('固件 V1.2.1 · bbbbbbbb…')
 expect(page.locator('#device-version')).to_have_attribute('aria-label','固件版本 1.2.1，完整提交 '+state['sha'])
 assert state.get('trace_reads',0)==0,'collapsed history must not cause full snapshot polling'
 for width in (320,375,680,768,1024,1440):
  assert_health_layout(width)
  page.locator('#ota-download-history').evaluate('e=>e.open=true')
  expect(page.locator('#ota-download-requests')).to_contain_text('DNS 解析失败')
  expect(page.locator('#ota-download-requests')).to_contain_text('TLS 连接失败')
  assert page.locator('#ota-download-requests .ota-request').count()==2
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  assert page.locator('#ota-download-requests').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
 page.locator('#ota-download-history').evaluate('e=>e.open=false')
 for width in (375,1440):
  page.set_viewport_size({'width':width,'height':1000});page.locator('#ota-download-history').evaluate('e=>e.open=true');page.locator('#ota-download-history').scroll_into_view_if_needed();page.screenshot(path=str(out/('diagnostics-'+str(width)+'.png')),full_page=True)
 for width in (320,375,680,768,1024,1440):
  page.set_viewport_size({'width':width,'height':1000});reveal_health('#server-ca')
  geometry=page.locator('#server-ca').evaluate("e=>{const r=e.getBoundingClientRect(),p=e.closest('.field').getBoundingClientRect();return {font:parseFloat(getComputedStyle(e).fontSize),inside:r.left>=p.left-1&&r.right<=p.right+1,overflow:document.documentElement.scrollWidth>innerWidth+1}}")
  assert geometry['font']>=16 and geometry['inside'] and not geometry['overflow'],(width,geometry)
  assert page.locator('#server-public').evaluate('e=>e.getBoundingClientRect().width<=24')
 page.locator('#ota-download-history').evaluate('e=>e.open=false')
 page.set_viewport_size({'width':1280,'height':1000})
 expect(page.locator('#psram-free')).to_contain_text('6.68 MiB')
 expect(page.locator('#ota-install')).to_be_disabled()
 reveal_health('#diagnose').click();expect(page.locator('#diagnostics')).to_contain_text('PSRAM')
 page.locator('#server-new').click()
 page.locator('#server-name').fill('VM');page.locator('#server-url').fill('https://vm.test');page.locator('#server-ca').fill('test-private-ca');page.locator('#server-save').click()
 expect(page.locator('#server-count')).to_contain_text('2 / 8')
 assert state['saved'][0]['id'] is None
 assert state['saved'][0]['ca_pem']=='test-private-ca'
 expect(page.locator('#server-ca')).to_have_value('')
 expect(page.locator('#server-name')).to_have_value('VM')
 page.locator('#server-public').check()
 page.locator('#server-name').fill('VM revised');page.locator('#server-save').evaluate("b=>{b.click();b.click()}")
 expect(page.locator('#server-list')).to_contain_text('VM revised')
 assert len([x for x in state['saved'] if x['action']=='save'])==2
 assert state['saved'][1]['ca_pem']==''
 page.locator('#server-list').select_option('0');expect(page.locator('#server-name')).to_have_value('PC')
 page.locator('#server-select').click();expect(page.locator('#server-message')).to_contain_text('已切换服务器')
 page.locator('#server-list').select_option('1')
 page.locator('#server-delete').click();assert len(nodes)==2
 dialogs['accept']=True;page.locator('#server-delete').click()
 expect(page.locator('#server-count')).to_contain_text('1 / 8')
 assert len(nodes)==1 and nodes[0]['name']=='PC' and state['saved'][-1]=={'action':'delete','id':1}
 dialogs['accept']=False
 with page.expect_download() as d:reveal_health('#export-diag').click()
 report=json.loads(d.value.path().read_text());assert 'password' not in report and report['flash_bytes']==16777216
 exported=json.dumps(report);assert all(secret not in exported for secret in ('must-not-export','trace-secret','private-mirror.invalid','private-device-id','192.0.2.44'))
 assert report['ota_http']['current_target_version']=='1.2.30' and report['ota_http']['current_target_commit']=='d'*40
 assert len(report['ota_http']['requests'])==2 and report['ota_http']['requests'][0]['cause']=='dns' and report['ota_http']['requests'][1]['http_status']==302 and report['ota_http']['requests'][1]['tls_code']==-9984
 assert report['web_storage']['spiffs_error']==-10001 and report['web_storage']['sys_errno']==28 and report['web_storage']['failure_space']['deleted_pages']==22220
 assert report['web_storage']['slot_reused'] and report['web_storage']['reused_files']==153 and report['web_storage']['reuse_check_ms']==4000
 assert report['app_storage']['write_calls']==90 and report['app_storage']['buffer_bytes']==16384 and report['app_storage']['verified']
 assert 'app-private' not in json.dumps(report)
 assert report['web_storage']['legacy_files_removed']==149 and report['web_storage']['legacy_bytes_removed']==2743887 and report['web_storage']['legacy_files_kept']==2
 assert page.evaluate("safeOtaStorage({schema:1,stage:'retire-legacy',failed_stage:'legacy-compare'}).failed_stage")=='legacy-compare'
 assert 'storage-secret' not in exported and 'private-storage.invalid' not in exported
 (out/'redacted-export.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 # A later poll must retain both failures, including their source and action.
 page.locator('#ota-download-history summary').click()
 page.evaluate('refresh()');expect(page.locator('#ota-download-requests')).to_contain_text('HTTP 302')
 assert page.locator('#ota-download-requests .ota-request').count()==2
 state['trace_http_error']=True;page.evaluate('loadOtaTrace("network-failure")');expect(page.locator('#ota-download-requests')).to_contain_text('读取下载诊断失败')
 page.locator('#ota-download-history summary').click();state['trace_http_error']=False;page.locator('#ota-download-history summary').click();expect(page.locator('#ota-download-requests')).to_contain_text('HTTP 302')
 page.locator('#ota-download-history summary').click();state['hold_trace']=True;page.locator('#ota-download-history summary').click();page.wait_for_function('!!otaTraceRead');page.wait_for_timeout(50);assert held_trace_routes
 page.locator('#ota-download-history summary').click();state['hold_trace']=False;page.locator('#ota-download-history summary').click();expect(page.locator('#ota-download-requests')).to_contain_text('HTTP 302')
 assert page.locator('#ota-download-history').evaluate('e=>e.open')
 original=list(trace['requests'])
 trace['available']=False;page.evaluate('loadOtaTrace("allocation-failure")');expect(page.locator('#ota-download-requests')).to_contain_text('暂不可用');assert page.locator('.ota-request').count()==0
 trace['available']=True;trace['requests']=[];trace['total_requests']=0;page.evaluate('loadOtaTrace("empty")');expect(page.locator('#ota-download-history')).to_be_hidden()
 page.locator('#ota-download-history').evaluate('e=>e.open=false')
 page.wait_for_timeout(30);before_trace=state.get('trace_reads',0);page.evaluate('refresh()');assert state.get('trace_reads',0)==before_trace
 trace['requests']=[dict(original[i%2],sequence=i+1,operation=i+1) for i in range(20)];trace['total_requests']=20
 page.evaluate('refresh()');page.locator('#ota-download-history summary').click();expect(page.locator('.ota-request')).to_have_count(16)
 with page.expect_download() as d:reveal_health('#export-diag').click()
 capped=json.loads(d.value.path().read_text())['ota_http']['requests'];assert len(capped)==16 and capped[0]['sequence']==5 and capped[-1]['sequence']==20
 trace['requests']=original;trace['total_requests']=2;page.evaluate('refresh()')
 page.locator('#ota-download-history').evaluate('e=>e.open=false')
 page.locator('#ota-check').click();expect(page.locator('#ota-install')).to_be_enabled(timeout=10000)
 expect(page.locator('#ota-message')).to_contain_text('来源：云端镜像')
 assert 'V1.2.1 首次启用 OTA' not in page.locator('body').inner_text()
 page.locator('#ota-install').click();assert state['starts']==0
 dialogs['accept']=True;page.locator('#ota-install').click()
 expect(page.locator('#ota-message')).to_contain_text('模拟网页哈希不匹配',timeout=15000)
 assert state['starts']==1 and state['version']=='1.2.1'
 assert page.evaluate("sessionStorage.getItem('fluxscope-ota-target')") is None
 state['fail_update']=False
 page.locator('#ota-check').click();expect(page.locator('#ota-install')).to_be_enabled(timeout=10000)
 page.locator('#ota-install').click()
 expect(page.locator('#ota-message')).to_contain_text('正在下载并校验网页 30% · 73 秒',timeout=10000)
 expect(page.locator('#ota-check')).to_be_disabled();expect(page.locator('#ota-install')).to_be_disabled()
 expect(page.locator('#ota-message')).to_contain_text('正在写入并校验备用网页 30% · 73 秒',timeout=10000)
 expect(page.locator('#ota-message')).to_contain_text('更新成功：V1.2.2',timeout=15000)
 # Independent status requests can straddle reboot in either direction. A new
 # device identity plus an old OTA response must not confirm the target early.
 mixed=page.evaluate("target=>{setPending({version:'1.2.2',commit:target,reloaded:false});const result=renderOta({version:'1.2.2',build_sha:target},{state:'idle',current_version:'1.2.1',busy:false,pending_verify:false,ota_trust_ready:true});return {result,retained:!!pending}}",commit)
 assert mixed['result']!='confirmed' and mixed['retained']
 page.evaluate('setPending(null)')
 # Real browser regression for the observed six-minute false failure: keep
 # the backend busy for >180 polls, then complete the same target. Accelerate
 # only the existing 2s observation timer; do not submit another installation.
 page.evaluate("""() => {
  window.__otaTimer=window.setTimeout;window.__otaNow=performance.now.bind(performance);window.__otaClock=0;window.__otaAdvance=2000;
  performance.now=()=>window.__otaClock;
  window.setTimeout=(fn,ms,...args)=>window.__otaTimer(()=>{if(ms===2000)window.__otaClock+=window.__otaAdvance;fn(...args)},ms===2000?0:ms);
 }""")
 state.update(version='1.2.1',sha='b'*40,phase='writing-web',long_update=185,long_reads=0)
 starts_before=state['starts']
 page.evaluate("target=>{setPending({version:'1.2.2',commit:target,reloaded:false});void watchUpdate()}",commit)
 page.wait_for_function('!watching && !pending',timeout=30000)
 expect(page.locator('#ota-message')).to_contain_text('更新成功：V1.2.2',timeout=30000)
 assert state['long_reads']>=185 and state['starts']==starts_before
 assert page.evaluate("sessionStorage.getItem('fluxscope-ota-target')") is None
 # Ending browser observation must preserve an active target and busy controls.
 state.update(version='1.2.1',sha='b'*40,phase='writing-web',long_update=10000,long_reads=0)
 page.evaluate("target=>{window.__otaAdvance=120000;setPending({version:'1.2.2',commit:target,reloaded:false});void watchUpdate()}",commit)
 page.wait_for_function('!watching',timeout=15000)
 expect(page.locator('#ota-message')).to_contain_text('设备仍在更新，目标版本已保留',timeout=15000)
 assert page.evaluate("JSON.parse(sessionStorage.getItem('fluxscope-ota-target')).commit")==commit
 expect(page.locator('#ota-install')).to_be_disabled();expect(page.locator('#ota-check')).to_be_disabled()
 assert state['starts']==starts_before
 state.update(version='1.2.2',sha=commit,phase='confirmed',long_update=0)
 page.evaluate('void watchUpdate()')
 expect(page.locator('#ota-message')).to_contain_text('更新成功：V1.2.2',timeout=15000)
 page.evaluate('window.setTimeout=window.__otaTimer;performance.now=window.__otaNow')
 # Regression: a reset into the old image clears the device's in-RAM target.
 # The user must get a terminal failure and usable check controls, not a long
 # target-confirmation wait or an automatic duplicate installation request.
 state.update(version='1.2.1',sha='b'*40,phase='idle',returned_old_idle=True)
 page.evaluate("target=>setPending({version:'1.2.2',commit:target,reloaded:false})",commit)
 starts_before=state['starts']
 page.evaluate('void watchUpdate()')
 expect(page.locator('#ota-message')).to_contain_text('更新未完成',timeout=15000)
 expect(page.locator('#ota-check')).to_be_enabled()
 expect(page.locator('#ota-source-check')).to_be_enabled()
 expect(page.locator('#ota-install')).to_be_disabled()
 expect(page.locator('#ota-cancel')).to_be_disabled()
 assert page.evaluate("sessionStorage.getItem('fluxscope-ota-target')") is None
 assert state['starts']==starts_before,'Recovery must not submit another install'
 state['returned_old_idle']=False
 assert state['starts']==2
 expect(page.locator('#device-version')).to_contain_text('V1.2.2')
 reveal_health('#subnet').fill('11');dialogs['accept']=False;reveal_health('#change-subnet').click();assert not state['addresses']
 dialogs['accept']=True;reveal_health('#change-subnet').click()
 expect(page.locator('#ota-message')).to_contain_text('192.168.11.1')
 assert state['addresses']==[{'subnet':11,'confirm':'change-address'}]
 state['trust_ready']=False;state['phase']='idle'
 page.reload();expect(page.locator('#ota-message')).to_contain_text('未启用无线 OTA')
 expect(page.locator('#ota-check')).to_be_disabled();expect(page.locator('#ota-install')).to_be_disabled()
 assert state['starts']==2
 dialogs['accept']=False;reveal_health('#reset-mobile').click();assert state.get('mobile_reset_calls',0)==0
 dialogs['accept']=True;reveal_health('#reset-mobile').click();expect(page.locator('#reset-mobile-status')).to_contain_text('USB interface only')
 state['usb_reset']=True;reveal_health('#reset-mobile').click();expect(page.locator('#reset-mobile-status')).to_contain_text('密码已重置')
 assert state['mobile_reset_calls']==2
 for phase,message in [('checking-app','正在校验固件'),('writing-app','正在写入备用固件 37%'),('downloading','正在下载固件 37%')]:
  rendered=page.evaluate("phase=>{renderOta({version:'1.2.2'},{state:phase,busy:true,progress:37,ota_trust_ready:true,phase_seconds:8});return {message:$('ota-message').textContent,cancel:$('ota-cancel').disabled,check:$('ota-check').disabled,install:$('ota-install').disabled}}",phase)
  assert message in rendered['message'] and not rendered['cancel'] and rendered['check'] and rendered['install'],rendered
 assert not errors,errors
 browser.close()
 print('PASS: device health browser, responsive layout 320/375/680/768/1024/1440px, long build SHA, spaced actions, real-field diagnostics, node create/edit/select/delete, redacted export, OTA cancel/failure/retry/confirmation/progress/commit, alternate address (mock device)')
