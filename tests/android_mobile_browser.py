"""Actual mobile DOM with synthetic device APIs: authentication, navigation and recovery."""
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
import json
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import click_control,reveal_control
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reports/android-mobile';OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
 browser=p.chromium.launch();context=browser.new_context(is_mobile=True,has_touch=True,user_agent='Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36',viewport={'width':375,'height':812})
 errors=[];calls=[]
 state={'password_set':False,'via_ap':False,'authenticated':False,'fail_state':False,'fail_login':False,'network_fail':False,'resource_fail':False}
 def route(r):
  path=urlsplit(r.request.url).path;q=parse_qs(urlsplit(r.request.url).query)
  if path=='/api/mobile/state':
   if state['fail_state']:return r.fulfill(status=403,body='DEVICE_ORIGIN')
   return r.fulfill(json=state|{'hostname':'fluxscope-ddeeff'})
  if path=='/api/mobile/login':
   calls.append(r.request.post_data_json)
   if state['fail_login']:return r.fulfill(status=403,body='DEVICE_ORIGIN')
   if r.request.post_data_json['password']!='abc123':return r.fulfill(status=403,body='密码不正确')
   state['password_set']=state['authenticated']=True;return r.fulfill(json={'ok':True})
  if path.startswith('/api/'):
   if not state['authenticated']:return r.fulfill(status=403,body='DEVICE_AUTH_REQUIRED: open /mobile.html')
   if state['network_fail'] and path=='/api/wifi/scan':return r.fulfill(status=503,body='WIFI_SCAN_FAILED')
   if path=='/api/device/status':return r.fulfill(json={'device_id':'AABBCCDDEEFF','wifi':True,'cloud':True,'cloud_url':'https://example.test','brightness':25,'busy':False})
   if path=='/api/device/diagnostics':return r.fulfill(json={'wifi_ip':'192.0.2.45'})
   if path=='/api/wifi/scan':return r.fulfill(json={'networks':[{'ssid':'Phone-Hotspot','rssi':-45}]})
   if path=='/api/hub/resources':
    if state['resource_fail']:return r.fulfill(status=400,body='RESOURCE_TEST_ERROR')
    if q.get('group',[''])[0]=='summary':return r.fulfill(json={'counts':{'datasets':25,'models':1,'weights':1}})
    if q.get('view')==['index']:
     items=[{'id':'r'+str(i),'name':'资源-'+str(i),'original_id':'r'+str(i),'category':'datasets'} for i in range(25)]+[{'id':'m','name':'GRU model','category':'models'},{'id':'w','name':'GRU · 25°C · HWFET','category':'weights'}]
     return r.fulfill(json={'format':'fluxscope.catalog.v1','revision':'a'*64,'part':0,'next':None,'total':27,'items':items,'counts':{'datasets':25,'models':1,'weights':1}})
    term=q.get('q',[''])[0];group=q.get('group',['datasets'])[0];n=int(q.get('page',['1'])[0]);items=[] if term else [{'name':'资源-'+str(i),'original_id':'r'+str(i),'files':{}} for i in range((n-1)*24,min(n*24,25))]
    return r.fulfill(json={'paged':True,'group':group,'page':n,'total':0 if term else 25,'items':items,'counts':{'datasets':25,'models':1,'weights':1}})
   if path!='/api/session/heartbeat':calls.append({'path':path,'body':r.request.post_data_json if r.request.post_data else None})
   return r.fulfill(json={'ok':True})
  file=ROOT/'web/portal'/(path.lstrip('/') or 'index.html')
  if file.is_file():return r.fulfill(body=file.read_bytes(),content_type={'.js':'text/javascript','.css':'text/css','.html':'text/html','.svg':'image/svg+xml'}.get(file.suffix,'text/plain'))
  return r.fulfill(status=404,body='Missing')
 def open_page():
  tab=context.new_page();tab.on('pageerror',lambda e:errors.append(str(e)));tab.route('**/*',route);return tab
 page=open_page();page.goto('http://192.0.2.44/mobile.html');expect(page.locator('#setup-guide')).to_contain_text('首次设密');expect(page.locator('#submit')).to_be_disabled();assert not calls
 state['via_ap']=True;page.goto('http://192.168.4.1/mobile.html');expect(page.locator('#submit')).to_have_text('保存设备密码')
 page.locator('#password').fill('abc12');page.locator('#submit').click();assert not calls
 page.locator('#password').fill('abc123');page.get_by_role('button',name='显示密码',exact=True).click();expect(page.locator('#password')).to_have_attribute('type','text');expect(page.locator('#password')).to_have_value('abc123');page.get_by_role('button',name='隐藏密码',exact=True).click();expect(page.locator('#password')).to_have_attribute('type','password')
 page.locator('#submit').click();page.wait_for_url('http://192.168.4.1/');expect(page.get_by_role('link',name='打开网络管理')).to_be_visible();assert page.locator('a[href="http://127.0.0.1:8879/"]').count()==0
 assert page.locator('#usb').evaluate('e=>e.previousElementSibling.textContent')=='设备连接'
 page.get_by_role('link',name='打开网络管理').click();page.locator('#connect').click();expect(page.locator('#message')).to_contain_text('请输入网络名称')
 assert page.locator('#usb').evaluate('e=>e.previousElementSibling.textContent')=='设备连接'
 state['network_fail']=True;page.locator('#scan').click();expect(page.locator('#message')).to_contain_text('WIFI_SCAN_FAILED');expect(page.locator('#scan')).to_be_enabled();state['network_fail']=False
 page.locator('#scan').click();page.get_by_role('button',name='选择',exact=True).click();expect(page.locator('#ssid')).to_have_value('Phone-Hotspot')
 page.locator('#password').fill('hotspot-123');page.get_by_role('button',name='显示 Wi-Fi 密码',exact=True).click();expect(page.locator('#password')).to_have_attribute('type','text');page.locator('#connect').click();expect(page.locator('#message')).to_have_text('操作已完成');expect(page.locator('#password')).to_have_value('');expect(page.locator('#password')).to_have_attribute('type','password')
 for id in ('disconnect','restart'):
  before=len(calls);page.once('dialog',lambda d:d.dismiss());click_control(page,'#'+id);expect(page.locator('#message')).to_have_text('已取消');assert len(calls)==before
 page.locator('#url').fill('https://example.test');page.locator('#save').click();expect(page.locator('#message')).to_have_text('操作已完成');page.locator('#test').click();expect(page.locator('#cloudSummary')).to_contain_text('数据 25')
 reveal_control(page,'#brightness').fill('35');page.locator('#ledSave').click();expect(page.locator('#message')).to_have_text('操作已完成');click_control(page,'#diag');expect(page.locator('#diagnostics')).to_contain_text('192.0.2.45')
 page.goto('http://192.168.4.1/resources.html');expect(page.locator('#resource-count')).to_have_text('27 项');page.select_option('#group','datasets');expect(page.locator('#resource-count')).to_have_text('25 项')
 page.locator('.catalog-row button').first.focus();page.keyboard.press('End');expect(page.locator('.catalog-row').last).to_contain_text('资源-24');assert page.locator('.catalog-row').count()<25
 page.locator('#search').fill('missing');page.locator('#search').press('Enter');expect(page.locator('#resource-empty')).to_contain_text('没有匹配资源');expect(page.locator('.catalog-row')).to_have_count(0);page.locator('#search').fill('');page.locator('#find').click();expect(page.locator('#resource-count')).to_have_text('25 项')
 state['resource_fail']=True;page.locator('#load').click();expect(page.locator('#message')).to_contain_text('RESOURCE_TEST_ERROR');expect(page.locator('#resource-count')).to_have_text('25 项');assert page.locator('.catalog-row').count()>0;state['resource_fail']=False;page.locator('#load').click();expect(page.locator('#message')).to_contain_text('目录 27 项')
 for name in ('index.html','network.html','resources.html','compute.html'):
  page.goto('http://192.168.4.1/'+name)
  for w in (320,375,680,768,1024,1440):
   page.set_viewport_size({'width':w,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(name,w)
  assert '电脑直连' not in page.locator('body').inner_text() and '电脑有网时更快' not in page.locator('body').inner_text()
 # Expiry redirects only on the explicit device error, with no task POST replay.
 page.close();page=open_page()
 state['authenticated']=False;state['via_ap']=False;page.goto('http://192.0.2.44/network.html');page.wait_for_url('**/mobile.html');expect(page.locator('#submit')).to_have_text('登录')
 page.locator('#password').fill('wrong6');page.locator('#submit').click();expect(page.locator('#message')).to_contain_text('密码不正确')
 state['fail_login']=True;page.locator('#password').fill('abc123');page.locator('#submit').click();expect(page.locator('#message')).to_contain_text('DEVICE_ORIGIN');state['fail_login']=False;page.locator('#submit').click();page.wait_for_url('http://192.0.2.44/');expect(page.get_by_role('link',name='打开网络管理')).to_be_visible();expect(page.locator('#submit')).to_have_count(0)
 page.close();page=open_page();pending_heartbeats=[]
 # Hold a real old-page request so case isolation is checked under unfinished
 # authentication work, rather than relying on the runner's response timing.
 page.route('**/api/session/heartbeat',lambda request:pending_heartbeats.append(request))
 with page.expect_request('**/api/session/heartbeat'):
  page.goto('http://192.0.2.44/mobile.html');page.wait_for_url('http://192.0.2.44/');expect(page.get_by_role('link',name='打开网络管理')).to_be_visible();expect(page.locator('#submit')).to_have_count(0)
 assert pending_heartbeats,'Expected unfinished old-page heartbeat'
 previous=page;previous.close();assert previous.is_closed()
 # This is a separate state-read failure case. Changing a shared server fixture
 # while the old homepage is live can redirect over the explicit new goto.
 state['authenticated']=False;state['fail_state']=True;page=open_page();page.goto('http://192.0.2.44/mobile.html');expect(page.locator('#retry-state')).to_be_visible();assert page.locator('#retry-state svg').count()==1;state['fail_state']=False;page.locator('#retry-state').click();expect(page.locator('#submit')).to_be_enabled()
 assert len([x for x in calls if 'password' in x])==4 and not errors,(calls,errors)
 page.screenshot(path=str(OUT/'mobile-login.png'),full_page=True);(OUT/'login-v129.json').write_text(json.dumps({'status':'PASS','login_requests':4,'device_navigation':True,'session_expiry':True,'network_resource_controls':True,'physical_phone':False}))
 browser.close()
print('PASS mobile 5/6-char boundary, eye, AP setup, login redirect, existing session, expiry re-login, network actions/cancel/retry, complete resource index/search/last item/retry, six widths; mocked device APIs')
