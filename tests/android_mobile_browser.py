"""Actual mobile DOM with simulated device APIs; C authentication is tested separately."""
from pathlib import Path
from urllib.parse import urlsplit
import json
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/android-mobile';OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
 browser=p.chromium.launch();page=browser.new_page(is_mobile=True,has_touch=True,viewport={'width':375,'height':812});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 calls=[];state={'password_set':False,'via_ap':False,'fail_state':False,'fail_login':False,'wifi_ip':'192.0.2.44'}
 def route(r):
  path=urlsplit(r.request.url).path
  if path=='/api/mobile/state':
   if state['fail_state']:return r.fulfill(status=403,body='DEVICE_ORIGIN')
   return r.fulfill(json={'password_set':state['password_set'],'via_ap':state['via_ap'],'hostname':'fluxscope-ddeeff'})
  if path=='/api/mobile/login':
   calls.append(r.request.post_data_json)
   if state['fail_login']:return r.fulfill(status=403,body='DEVICE_ORIGIN')
   if r.request.post_data_json['password']!='abc123':return r.fulfill(status=403,body='密码不正确')
   state['password_set']=True;return r.fulfill(json={'ok':True})
  if path=='/api/device/status':return r.fulfill(json={'device_id':'AABBCCDDEEFF'})
  if path=='/api/device/diagnostics':return r.fulfill(json={'wifi_ip':state['wifi_ip']})
  file=ROOT/'web/portal'/path.lstrip('/')
  if file.is_file():return r.fulfill(body=file.read_bytes(),content_type={'.js':'text/javascript','.css':'text/css','.html':'text/html'}[file.suffix])
  return r.fulfill(status=404,body='Missing')
 page.route('**/*',route);page.goto('http://192.0.2.44/mobile.html')
 expect(page.locator('#setup-guide')).to_contain_text('首次设密');expect(page.locator('#submit')).to_be_disabled();assert not calls
 state['via_ap']=True;page.goto('http://192.168.4.1/mobile.html');expect(page.locator('#submit')).to_have_text('保存设备密码');expect(page.locator('#submit')).to_be_enabled()
 page.locator('#password').fill('abc12');page.locator('#submit').click();assert not calls
 page.locator('#password').fill('abc123');page.get_by_role('button',name='显示密码',exact=True).click();expect(page.locator('#password')).to_have_attribute('type','text');expect(page.locator('#password')).to_have_value('abc123')
 page.get_by_role('button',name='隐藏密码',exact=True).click();expect(page.locator('#password')).to_have_attribute('type','password')
 page.locator('#submit').click();expect(page.locator('#ready')).to_be_visible();expect(page.locator('#password')).to_have_value('');expect(page.locator('#password')).to_have_attribute('type','password');expect(page.locator('#network')).to_have_attribute('href','http://192.0.2.44/mobile.html')
 state['via_ap']=False;page.goto('http://192.0.2.44/mobile.html');expect(page.locator('#submit')).to_have_text('登录')
 page.locator('#password').fill('wrong6');page.locator('#submit').click();expect(page.locator('#message')).to_contain_text('密码不正确')
 state['fail_login']=True;page.locator('#password').fill('abc123');page.locator('#submit').click();expect(page.locator('#message')).to_contain_text('DEVICE_ORIGIN');expect(page.locator('#message')).to_contain_text('独立浏览器')
 state['fail_login']=False;page.locator('#submit').click();expect(page.locator('#ready')).to_be_visible()
 state['wifi_ip']='0.0.0.0';page.locator('#refresh').click();expect(page.locator('#network-state')).to_contain_text('尚未连接');expect(page.locator('#network')).not_to_have_attribute('href')
 state['wifi_ip']='192.0.2.45';page.locator('#refresh').click();expect(page.locator('#network')).to_have_attribute('href','http://192.0.2.45/mobile.html')
 for width in (320,375,680,768,1024,1440):
  page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
  assert page.locator('label[for="password"]').count()==1
  field=page.locator('.password-field').bounding_box();eye=page.locator('#toggle-password').bounding_box();assert field['x']<=eye['x'] and eye['x']+eye['width']<=field['x']+field['width']+1
  for a in page.locator('.actions').all():
   assert a.evaluate("e=>parseFloat(getComputedStyle(e).gap)>=8") and a.evaluate('e=>e.scrollWidth<=e.clientWidth')
 page.evaluate("document.documentElement.style.zoom='2'");assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 page.screenshot(path=str(OUT/'mobile-login.png'),full_page=True)
 state['fail_state']=True;page.reload();expect(page.locator('#message')).to_contain_text('DEVICE_ORIGIN');expect(page.locator('#retry-state')).to_be_visible()
 state['fail_state']=False;page.locator('#retry-state').click();expect(page.locator('#submit')).to_be_enabled()
 assert len(calls)==4 and not errors,(calls,errors)
 (OUT/'login-v127.json').write_text(json.dumps({'status':'PASS','requests':len(calls),'geometry_widths':[320,375,680,768,1024,1440],'physical_phone':False}))
 browser.close()
print('PASS Android touch emulation: AP-only first setup, 5/6-char boundary, password eye, existing password on STA, DEVICE_ORIGIN feedback/retry, IP change, six widths and 200% zoom; not physical Android')
