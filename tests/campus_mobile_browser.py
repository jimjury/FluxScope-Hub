"""Real rendering/touch/history with simulated device and school APIs; no physical radio."""
import ast,json,os,base64
from pathlib import Path
from ui_navigation_support import click_control,reveal_control
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];ENGINE=os.environ.get('FLUX_BROWSER','chromium')
OUT=ROOT/'reports/v1212'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
tree=ast.parse((ROOT/'tests/generic_trajectory_browser.py').read_text())
FIXTURE=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FIXTURE' for t in n.targets))
state={'ssid':'校园网-测试','connected':True,'scan_fail':False,'campus_fail':False,'active':False,'checking':False,'internet':'unchecked','portal_url':'','writes':[]}
def route(r):
 u=urlsplit(r.request.url);p=u.path;q=parse_qs(u.query)
 def reply(obj,status=200):return r.fulfill(status=status,json=obj) if not isinstance(obj,str) else r.fulfill(status=status,body=obj)
 if p.startswith('/api/'):
  if p=='/api/device/status':return reply({'device_id':'AABBCCDDEEFF','wifi':state['connected'],'wifi_ssid':state['ssid'],'wifi_rssi':-42,'cloud':False,'cloud_url':'','brightness':25,'busy':False})
  if p=='/api/wifi/scan':
   if state['scan_fail']:return reply('Wi-Fi scan failed',503)
   return reply({'networks':[{'ssid':'校园网','rssi':-80,'authmode':0,'open':True},{'ssid':'校园网','rssi':-42,'authmode':0,'open':True,'access_points':3},{'ssid':'校园网','rssi':-55,'authmode':3},{'ssid':'eduroam','rssi':-30,'authmode':5,'enterprise':True},{'ssid':'<script>alert(1)</script>','rssi':-50,'authmode':0,'open':True}]})
  if p=='/api/wifi/connect':
   state['writes'].append(r.request.post_data_json);state['ssid']=r.request.post_data_json['ssid'];return reply({'ok':True})
  if p=='/api/wifi/campus' or p.startswith('/api/wifi/campus/'):
   if state['campus_fail']:return reply('模拟操作失败',503)
   if p.endswith('/start'):
    assert r.request.post_data_json=={'confirm':'campus-auth'};state['active']=True
   if p.endswith('/stop'):state['active']=False
   if p.endswith('/check'):state['checking']=True
   return reply({'active':state['active'],'starting':False,'checking':state['checking'],'state':state['internet'],'portal_url':state['portal_url'],'seconds_left':523 if state['active'] else 0,'hotspot':'FluxScope-DDEEFF','station_mac':'AA:BB:CC:DD:EE:FF','station_ip':'192.0.2.45','error':0})
  if p=='/api/mobile/state':return reply({'password_set':True,'via_ap':True,'authenticated':True})
  if p=='/api/device/servers':return reply({'servers':[],'active':-1})
  if p=='/api/hub/resources':
   if q.get('group')==['summary']:return reply({'counts':{'datasets':0,'models':0,'weights':0}})
   return reply({'paged':True,'page':1,'total':0,'items':[],'counts':{'datasets':0,'models':0,'weights':0}})
  if p=='/api/sd/status':return reply({'mounted':False,'busy':False})
  return reply({'ok':True})
 if p.startswith('/fluxscope'):
  rel=p[len('/fluxscope/'):];file=ROOT/'runtime/site'/(rel or 'index.html')
 else:file=ROOT/'web/portal'/(p.lstrip('/') or 'index.html')
 if file.is_file():return r.fulfill(body=file.read_bytes(),content_type={'.html':'text/html','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml','.json':'application/json','.csv':'text/csv'}.get(file.suffix,'application/octet-stream'))
 return reply('Missing '+p,404)
def geometry(page,label):
 page.evaluate('async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}');page.wait_for_timeout(180)
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(label,'horizontal overflow')
 bad=page.locator('.card:visible,dialog:visible,.panel:visible').evaluate_all('es=>es.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>({id:e.id,cls:e.className,box:[e.clientWidth,e.scrollWidth],children:[...e.children].map(c=>({html:c.outerHTML.slice(0,150),box:[c.getBoundingClientRect().left,c.getBoundingClientRect().right,c.scrollWidth,c.clientWidth]}))}))')
 assert not bad,(label,bad)
 if page.viewport_size['width']<=950:
  bad=page.locator('button:visible,select:visible,input:visible,summary:visible').evaluate_all('es=>es.filter(e=>!e.matches("[type=checkbox],[type=radio]")).filter(e=>e.getBoundingClientRect().height<44).map(e=>({id:e.id,h:e.getBoundingClientRect().height}))')
  assert not bad,(label,'touch',bad)
def shot(page,name):
 page.screenshot(path=str(OUT/(name+'.png')),animations='disabled')
 if name in ('phone-prediction','phone-network','phone-replay','phone-actual-inference','phone-actual-dark'):
  print('V1212_PREVIEW:'+json.dumps({'name':ENGINE+'-'+name,'data':base64.b64encode(page.screenshot(type='jpeg',quality=65,animations='disabled')).decode()}),flush=True)
with sync_playwright() as pw:
 browser=getattr(pw,ENGINE).launch()
 profiles=[('desktop',{'viewport':{'width':1440,'height':900}})]
 if ENGINE=='chromium':profiles.append(('phone',pw.devices['Pixel 7']))
 elif ENGINE=='webkit':profiles.append(('phone',pw.devices['iPhone 13']))
 else:profiles.append(('phone',{'viewport':{'width':393,'height':852},'has_touch':True,'device_scale_factor':2,'user_agent':'Mozilla/5.0 (Android 14; Mobile; rv:130.0) Gecko/130.0 Firefox/130.0'}))
 results=[]
 for name,profile in profiles:
  context=browser.new_context(**profile);page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(e.stack or str(e)));page.route('**/*',route);base='http://192.168.4.1'
  try:
   page.goto(base+'/');expect(page.locator('#wifi')).to_have_text(state['ssid'])
   page.get_by_role('link',name='打开网络管理').click();expect(page).to_have_url(base+'/network.html');geometry(page,(name,'network'))
   expect(page.locator('#campus-panel h2')).to_have_text('网络认证')
   assert not any(word in page.locator('#campus-panel').text_content() for word in ('学校','校园'))
   assert page.locator('#campus-panel > p:not([id])').count()==0
   expect(page.locator('#campus-open')).to_have_text('打开认证网页 ↗')
   state['scan_fail']=True;page.click('#scan');expect(page.locator('#message')).to_contain_text('scan failed');expect(page.locator('#scan')).to_be_enabled();state['scan_fail']=False
   page.click('#scan');expect(page.locator('#networks .network')).to_have_count(4)
   assert page.locator('#networks .network').filter(has_text='eduroam').get_by_role('button').is_disabled()
   assert page.locator('#networks script').count()==0
   rows=page.locator('#networks .network').filter(has=page.locator('b',has_text='校园网'))
   assert rows.count()==2;assert 'dBm' not in rows.first.inner_text()
   rows.first.get_by_role('button').click();expect(page.locator('#ssid')).to_have_value('校园网');page.click('#connect');expect(page.locator('#password')).to_have_value('');assert state['writes'][-1]=={'ssid':'校园网','password':''}
   click_control(page,'#campus-start');expect(page.locator('#campus-state')).to_contain_text('通道剩余');expect(page.locator('#campus-stop')).to_be_visible()
   click_control(page,'#campus-check');expect(page.locator('#campus-state')).to_contain_text('检测')
   state['checking']=False;state['internet']='portal';state['portal_url']='https://login.school.example.cn/?wlanuserip=192.0.2.45';page.reload();expect(page.locator('#campus-open')).to_have_attribute('href',state['portal_url'])
   expect(page.locator('#campus-open')).to_have_attribute('rel','noopener noreferrer')
   expect(page.locator('#campus-details')).to_contain_text('AA:BB:CC:DD:EE:FF')
   for bad in ('javascript:alert(1)','data:text/html,<script>x</script>','https://user:pw@evil.test/','http://a\\@evil.test/'):
    state['portal_url']=bad;page.reload();expect(page.locator('#campus-open')).to_have_attribute('href','http://neverssl.com/')
   state['portal_url']='';state['internet']='online';page.reload();expect(page.locator('#campus-state')).to_contain_text('已通过')
   click_control(page,'#campus-stop');expect(page.locator('#campus-stop')).not_to_be_visible()
   state['campus_fail']=True;click_control(page,'#campus-start');expect(page.locator('#campus-message')).to_contain_text('模拟操作失败');expect(page.locator('#campus-start')).to_be_enabled();state['campus_fail']=False;page.reload()
   if name=='phone':shot(page,'phone-network')
   # Every portal section has a direct home and destination link, without a forced detour.
   for path in ('resources.html','compute.html','network.html'):
    page.goto(base+'/'+path);page.locator('#home').click();expect(page).to_have_url(base+'/')
    page.go_back();expect(page).to_have_url(base+'/'+path);page.go_forward();expect(page).to_have_url(base+'/')
   if name=='desktop':
    for direct_path in ('resources.html','compute.html'):
     page.goto('https://server.example.test/'+direct_path)
     expect(page.locator('header a[href="/network.html"]')).to_have_count(0)
     expect(page.locator('#home')).to_have_attribute('href','/pc.html')
     expect(page.locator('header nav')).to_have_attribute('aria-label','工作台页面')
   page.goto(base+'/fluxscope/');page.wait_for_function('typeof S!=="undefined" && !!S.overviewZoom && !document.getElementById("workbenchLoading")')
   page.evaluate(FIXTURE);page.evaluate('document.getElementById("chartEmpty").classList.add("hidden")')
   geometry(page,(name,'workbench'))
   if name=='phone':
    assert page.locator('.crystal').bounding_box()['height']<=115
    assert page.locator('#transport').bounding_box()['height']<=155
    shot(page,'phone-prediction')
   for tab in ('assets','history','guide','studio'):
    click_control(page,'[data-tab='+tab+']');expect(page.locator('body')).to_have_attribute('data-page',tab)
    page.wait_for_timeout(100);geometry(page,(name,tab))
   click_control(page,'[data-tab=assets]');page.wait_for_function('history.state?.fluxscopeNavigation?.tab==="assets"')
   page.evaluate("()=>{const u=new URL(location.href);u.searchParams.set('run','RUN_remote_00000000000000000000000000000000');history.replaceState(history.state,'',u);clearRunLink()}")
   assert page.evaluate("!new URL(location.href).searchParams.has('run') && !!history.state.fluxscopeNavigation")
   page.go_back();expect(page.locator('body')).to_have_attribute('data-page','studio');page.go_forward();expect(page.locator('body')).to_have_attribute('data-page','assets')
   page.reload();page.wait_for_function('typeof S!=="undefined" && !!S.overviewZoom && !document.getElementById("workbenchLoading")');expect(page.locator('body')).to_have_attribute('data-page','assets')
   click_control(page,'[data-tab=studio]');page.evaluate(FIXTURE)
   if name=='phone':
    page.get_by_role('button',name='参数',exact=True).click();d=page.get_by_role('dialog',name='参数与连接',exact=True);expect(d).to_be_visible();page.wait_for_timeout(150)
    page.go_back();expect(d).not_to_be_visible();page.go_forward();expect(d).to_be_visible()
    page.get_by_role('group',name='参数分组').get_by_role('button',name='设置',exact=True).click();page.locator('#openAdvanced').click();expect(page.locator('#advancedDialog')).to_be_visible();page.wait_for_timeout(150);page.go_back();expect(page.locator('#advancedDialog')).not_to_be_visible();expect(d).to_be_visible();d.get_by_role('button',name='关闭',exact=True).click();expect(d).not_to_be_visible();page.wait_for_timeout(150)
    page.get_by_role('button',name='更多',exact=True).click();more=page.get_by_role('dialog',name='更多操作',exact=True);expect(more).to_be_visible()
    page.locator('#openResults').click();expect(page.locator('#resultsDialog')).to_be_visible();expect(more).not_to_be_visible();page.wait_for_timeout(150);page.locator('#closeResults').click();expect(page.locator('#resultsDialog')).not_to_be_visible();expect(more).not_to_be_visible();page.wait_for_timeout(150)
    page.get_by_role('button',name='图表工具',exact=True).click();tools=page.get_by_role('dialog',name='图表工具',exact=True);expect(tools).to_be_visible();page.wait_for_timeout(150);page.keyboard.press('Escape');expect(tools).not_to_be_visible();page.wait_for_timeout(150)
    page.get_by_role('button',name='指标',exact=True).click();page.wait_for_timeout(150);page.go_back();expect(page.locator('body')).to_have_attribute('data-mobile-view','chart')
    assert page.evaluate('S.points.length')==30
    page.get_by_role('button',name='更多',exact=True).click();reveal_control(page,'.preview-device-options a[href="/network.html"]');expect(more.get_by_role('link',name='网络管理',exact=True)).to_be_visible();more.get_by_role('button',name='关闭',exact=True).click();page.wait_for_timeout(150)
    if ENGINE=='chromium':
     current=page.url;page.evaluate('S.active=true')
     page.once('dialog',lambda d:d.dismiss());page.locator('.preview-brand').click()
     expect(page).to_have_url(current);page.evaluate('S.active=false')
    page.evaluate("setStatus('running');S.active=true;S.paused=false")
    shot(page,'phone-replay');page.evaluate("S.active=false;setStatus('completed')")
   for w,h in ((320,740),(375,812),(680,900),(768,1024),(812,375),(1024,640),(1440,900)):
    page.set_viewport_size({'width':w,'height':h});geometry(page,(name,w,h))
    if w<=950:
     assert page.locator('.readout-card').evaluate('e=>{const r=e.getBoundingClientRect();return [...e.querySelectorAll(".crystal,.display-control:not(.hidden),.readout-stats")].filter(n=>n.getClientRects().length).every(n=>{const b=n.getBoundingClientRect();return b.left>=r.left-1&&b.right<=r.right+1&&b.bottom<=r.bottom-8})}')
    else:
     assert page.evaluate('()=>document.getElementById("transport").closest(".chart-card") && document.querySelector(".metric-grid").closest(".readout-card") && document.querySelector(".inputs-card").getBoundingClientRect().top>=document.querySelector(".chart-card").getBoundingClientRect().bottom-1')
     if w==1440 and h==900:assert page.evaluate('()=>[".readout-card",".inputs-card"].every(s=>document.querySelector(s).getBoundingClientRect().bottom<=innerHeight+1)'),(name,w,h,'normal desktop same-screen')
   page.set_viewport_size({'width':1440,'height':900});page.evaluate('document.documentElement.style.zoom="2"');geometry(page,(name,'zoom200'));page.evaluate('document.documentElement.style.zoom="1"')
   if name=='phone':
    page.set_viewport_size(profile['viewport'])
    page.wait_for_function("document.body.classList.contains('mobile-layout')")
    page.get_by_role('button',name='更多',exact=True).click()
    page.locator('#mobileSpeed').select_option('3');page.locator('#demoRun').click()
    expect(page.get_by_role('dialog',name='更多操作',exact=True)).not_to_be_visible()
    page.wait_for_function("S.summary?.status==='completed' && !S.active && !S.demoLoading",timeout=45000)
    assert page.evaluate('S.points.length>0 && S.points.every(p=>Number.isFinite(p.prediction))')
    geometry(page,'actual mobile demo inference');shot(page,'phone-actual-inference')
    page.get_by_role('button',name='更多',exact=True).click();page.locator('#themeToggle').click()
    page.get_by_role('dialog',name='更多操作',exact=True).get_by_role('button',name='关闭',exact=True).click();page.wait_for_timeout(150)
    geometry(page,'dark actual mobile inference');shot(page,'phone-actual-dark')
   assert not errors,errors
   results.append({'engine':ENGINE,'profile':name,'passed':True,'physical_device':False})
  except BaseException:
   try:shot(page,name+'-failure')
   except Exception:pass
   raise
  finally:context.close()
 browser.close()
(OUT/'result.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print('PASS WiFi names/security grouping, campus status/control/errors/URL safety, direct page links, browser back/forward/reload, nested dialogs, compact phone controls and responsive geometry')
