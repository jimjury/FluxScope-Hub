"""Original device settings controllers with synthetic APIs; geometry and actions."""
from pathlib import Path
from urllib.parse import urlsplit
import json
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import reveal_control,click_control
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reports/device-settings';OUT.mkdir(parents=True,exist_ok=True)
evidence={'checks':[],'errors':[],'posts':[]};brightness=25
with sync_playwright() as pw:
 browser=pw.chromium.launch();ctx=browser.new_context(permissions=['clipboard-read','clipboard-write']);page=ctx.new_page();page.on('pageerror',lambda e:evidence['errors'].append(str(e)))
 def route(r):
  global brightness
  path=urlsplit(r.request.url).path
  if r.request.method=='POST':
   body=r.request.post_data_json;evidence['posts'].append({'path':path,'body':body})
   if path=='/api/led/config':brightness=body['brightness']
   return r.fulfill(json={'ok':True})
  if path=='/api/device/status':return r.fulfill(json={'version':'1.2.38','device_id':'TEST-DEVICE','build_sha':'a'*40,'brightness':brightness,'wifi':True,'wifi_ssid':'Public-AP','cloud':True,'led':'网页在线','color':'#25ac70'})
  if path=='/api/device/diagnostics':return r.fulfill(json={'wifi':True,'wifi_ip':'192.0.2.123','heap_free':8000000,'heap_min':7000000,'psram_free':8000000,'flash_bytes':16777216,'spiffs_total':8000000,'spiffs_used':4000000})
  if path=='/api/device/servers':return r.fulfill(json={'items':[],'count':0,'active':-1})
  if path=='/api/device/ota/status':return r.fulfill(json={'state':'idle','current_version':'1.2.38','busy':False,'ota_supported':True,'ota_trust_ready':True})
  if path.startswith('/api/'):return r.fulfill(json={'ok':True})
  file=ROOT/'firmware/main/health.html' if path=='/health.html' else ROOT/'web/portal'/path.lstrip('/')
  if file.is_file():return r.fulfill(body=file.read_bytes(),content_type={'.html':'text/html','.css':'text/css','.js':'text/javascript','.svg':'image/svg+xml'}.get(file.suffix,'text/plain'))
  return r.fulfill(status=404,body='missing')
 page.route('https://device.test/**',route)
 for name in ['health','network']:
  for width in [320,375,680,768,1024,1440]:
   page.set_viewport_size({'width':width,'height':1000});page.goto('https://device.test/'+name+'.html');tabs=page.locator('.maintenance-menu [role=tab]');expect(tabs.first).to_have_attribute('aria-selected','true');assert page.locator('.maintenance-panel:visible').count()==1
   for tab in tabs.all():
    tab.click();assert page.locator('#'+tab.get_attribute('aria-controls')).is_visible();assert page.locator('.maintenance-panel:visible').count()==1;assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
   tabs.first.click();tabs.first.focus();page.keyboard.press('ArrowRight' if width<=680 else 'ArrowDown');expect(tabs.nth(1)).to_have_attribute('aria-selected','true');tabs.first.click()
   if name=='health':
    expect(page.locator('#copy-wifi-address')).to_be_enabled();assert page.locator('#copy-wifi-address').inner_text()=='';assert page.locator('#copy-wifi-address svg').bounding_box()['width']==16;assert page.locator('#copy-wifi-address').bounding_box()['height']>=44
    page.locator('#copy-wifi-address').click();assert page.evaluate('navigator.clipboard.readText()')=='http://192.0.2.123/mobile.html'
    if width==1440:
     cards=page.locator('.health-metrics>.card').evaluate_all('es=>es.map(e=>({top:e.getBoundingClientRect().top,width:e.getBoundingClientRect().width}))');assert len(cards)==5;assert max(c['top'] for c in cards)-min(c['top'] for c in cards)<1;assert max(c['width'] for c in cards)-min(c['width'] for c in cards)<1
   else:
    assert page.locator('.native-status-details details').get_attribute('open') is not None
    eye=page.locator('#toggle-password').bounding_box();field=page.locator('#password').bounding_box();assert abs((eye['y']+eye['height']/2)-(field['y']+field['height']/2))<=1;assert eye['x']>=field['x'] and eye['x']+eye['width']<=field['x']+field['width']+1
    buttons=page.locator('#connect').bounding_box();assert buttons['y']>=field['y']+field['height']+19
    if width>680:
     cards=page.locator('.network-layout>article').evaluate_all('es=>es.map(e=>e.getBoundingClientRect().height)');assert abs(cards[0]-cards[1])<1
    reveal_control(page,'#diag');assert page.locator('#diagnostics').evaluate('e=>getComputedStyle(e).backgroundColor')=='rgba(0, 0, 0, 0)';tabs.first.click()
   if width in [375,1440]:page.screenshot(path=str(OUT/(name+'-'+str(width)+'.png')),full_page=True)
   evidence['checks'].append({'page':name,'width':width,'all_panels':tabs.count(),'geometry':'PASS'})
  if name=='health':
   page.goto('https://device.test/health.html#backup-usb');expect(page.locator('#backup-usb')).to_be_visible();page.locator('#subnet').fill('12');page.locator('#health-diagnostic-tab').click();page.locator('#backup-usb-tab').click();expect(page.locator('#subnet')).to_have_value('12')
 page.goto('https://device.test/network.html');page.locator('#password').fill('public-password');page.locator('#toggle-password').click();expect(page.locator('#password')).to_have_attribute('type','text');page.locator('#toggle-password').click();expect(page.locator('#password')).to_have_attribute('type','password');page.locator('#brightness').fill('37');page.locator('#ledSave').click();expect(page.locator('#message')).to_have_text('操作已完成');assert any(p['path']=='/api/led/config' and p['body']=={'brightness':37} for p in evidence['posts']);click_control(page,'#diag');expect(page.locator('#diagnostics')).to_contain_text('192.0.2.123')
 assert not evidence['errors'],evidence['errors'];evidence['status']='PASS';(OUT/'result.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('PASS original settings panels, defaults, hashes/drafts, copy icon, actual controller requests and six-width geometry')
