"""Browser simulation of the embedded device health page; not ESP32 hardware."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
import json
ROOT=Path(__file__).resolve().parents[1]
origin='http://hub.test'
commit='a'*40
state={'version':'1.2.1','sha':'b'*40,'phase':'idle','reads':0,'starts':0,'saved':[],'addresses':[]}
nodes=[{'id':0,'name':'PC','url':'https://pc.test','active':True,'has_token':True}]
with sync_playwright() as pw:
 browser=pw.chromium.launch()
 page=browser.new_page(accept_downloads=True)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 dialogs={'accept':False}
 page.on('dialog',lambda d:d.accept() if dialogs['accept'] else d.dismiss())
 def route(r):
  path=urlsplit(r.request.url).path
  if path=='/health.html':
   return r.fulfill(body=(ROOT/'firmware/main/health.html').read_bytes(),content_type='text/html')
  if path=='/api/device/status':
   return r.fulfill(json={'version':state['version'],'build_sha':state['sha'],'usb_profile':'rndis','device_id':'test','wifi':True,'cloud':False})
  if path=='/api/device/diagnostics':
   return r.fulfill(json={'heap_free':123456,'heap_min':80000,'psram_free':7000000,'flash_bytes':16777216,'spiffs_total':9000000,'spiffs_used':800000,'ota_supported':True,'ota_slot_bytes':3145728,'clock_ready':True,'wifi':True,'reset_reason':1,'password':'must-not-export'})
  if path=='/api/device/servers':
   if r.request.method=='POST':
    body=r.request.post_data_json;state['saved'].append(body)
    if body['action']=='save':
     assert body['id'] is None and body['name']=='VM'
     nodes.append({'id':1,'name':'VM','url':body['url'],'active':False})
    return r.fulfill(json={'ok':True})
   return r.fulfill(json={'items':nodes,'active':0,'count':len(nodes)})
  if path=='/api/device/ota/check':
   state['phase']='available';return r.fulfill(json={'state':'checking'})
  if path=='/api/device/ota/start':
   assert r.request.post_data_json=={'version':'1.2.2','commit':commit}
   state['starts']+=1;state['phase']='staging-web'
   return r.fulfill(json={'state':'staging-web'},status=202)
  if path=='/api/device/ota/status':
   phase=state['phase']
   if phase=='staging-web':
    state['reads']+=1
    # The two status requests can straddle a reboot. Return a confirmed OTA state
    # before device status has caught up; the browser must keep verifying.
    if state['reads']>=2:
     state.update(version='1.2.2',sha=commit,phase='confirmed');phase='confirmed'
   return r.fulfill(json={'state':phase,'current_version':state['version'],'latest_version':'1.2.2','commit':commit,'size':2000000,'web_size':720000,'progress':100 if phase=='confirmed' else 30 if phase=='staging-web' else 0,'busy':phase=='staging-web','pending_verify':False,'ota_supported':True})
  if path=='/api/device/address':
   state['addresses'].append(r.request.post_data_json);return r.fulfill(json={'ok':True})
  raise AssertionError('Unexpected route '+path)
 page.route(origin+'/**',route)
 page.goto(origin+'/health.html')
 expect(page.locator('#psram-free')).to_contain_text('6.68 MiB')
 expect(page.locator('#ota-install')).to_be_disabled()
 page.locator('#diagnose').click();expect(page.locator('#diagnostics')).to_contain_text('PSRAM')
 page.locator('#server-new').click()
 page.locator('#server-name').fill('VM');page.locator('#server-url').fill('https://vm.test');page.locator('#server-save').click()
 expect(page.locator('#server-count')).to_contain_text('2 / 8')
 assert state['saved'][0]['id'] is None
 with page.expect_download() as d:page.locator('#export-diag').click()
 report=json.loads(d.value.path().read_text());assert 'password' not in report and report['flash_bytes']==16777216
 page.locator('#ota-check').click();expect(page.locator('#ota-install')).to_be_enabled(timeout=10000)
 page.locator('#ota-install').click();assert state['starts']==0
 dialogs['accept']=True;page.locator('#ota-install').click()
 expect(page.locator('#ota-message')).to_contain_text('备用网页槽',timeout=10000)
 expect(page.locator('#ota-message')).to_contain_text('更新成功：V1.2.2',timeout=15000)
 assert state['starts']==1
 page.locator('#subnet').fill('11');page.locator('#change-subnet').click()
 expect(page.locator('#ota-message')).to_contain_text('192.168.11.1')
 assert state['addresses']==[{'subnet':11,'confirm':'change-address'}]
 assert not errors,errors
 browser.close()
 print('PASS: device health browser, real-field diagnostics, node creation, redacted export, OTA human confirmation/progress/commit, alternate address (mock device)')
