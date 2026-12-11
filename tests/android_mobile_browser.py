from pathlib import Path
import json
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
with sync_playwright() as p:
 browser=p.chromium.launch();page=browser.new_page(is_mobile=True,has_touch=True,viewport={'width':375,'height':812});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 calls=[]
 def route(r):
  path=r.request.url.split('http://device.test')[-1]
  if path=='/api/mobile/login':
   calls.append(r.request.post_data_json)
   return r.fulfill(json={'ok':True}) if r.request.post_data_json['password']=='correct-password' else r.fulfill(status=403,body='密码不正确')
  if path=='/api/device/status':return r.fulfill(json={'device_id':'AABBCCDDEEFF'})
  if path=='/api/device/diagnostics':return r.fulfill(json={'wifi_ip':'192.168.43.5'})
  file=ROOT/'web/portal'/path.lstrip('/')
  if file.is_file():return r.fulfill(body=file.read_bytes(),content_type={'.js':'text/javascript','.css':'text/css','.html':'text/html'}[file.suffix])
  return r.fulfill(status=404,body='Missing')
 page.route('**/*',route);page.goto('http://device.test/mobile.html')
 page.locator('#password').fill('wrong-password');page.locator('#submit').click();expect(page.locator('#message')).to_contain_text('密码不正确')
 page.locator('#password').fill('correct-password');page.locator('#submit').click();expect(page.locator('#ready')).to_be_visible();expect(page.locator('#password')).to_have_value('');expect(page.locator('#network')).to_contain_text('192.168.43.5')
 for width in (320,375,680,768,1024,1440):
  page.set_viewport_size({'width':width,'height':900})
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
  assert page.locator('label[for="password"]').count()==1
  for a in page.locator('.actions').all():
   assert a.evaluate("e=>parseFloat(getComputedStyle(e).gap)>=8")
   assert a.evaluate('e=>e.scrollWidth<=e.clientWidth')
 page.evaluate("document.documentElement.style.zoom='2'");assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 assert len(calls)==2 and not errors,errors
 out=ROOT/'reports/android-mobile';out.mkdir(parents=True,exist_ok=True)
 page.screenshot(path=str(out/'mobile-login.png'),full_page=True)
 browser.close()
print('PASS Android touch emulation: login failure/retry, address, password clearing, six widths, CSS zoom 200%; not physical Android or firmware authentication')
