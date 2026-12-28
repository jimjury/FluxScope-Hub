"""Real local HTTP and rendered QR decoding; device/radio state is synthetic."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
import threading,json,time,io,os
from PIL import Image
import zxingcpp
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reports/qr-access';OUT.mkdir(parents=True,exist_ok=True)
state={'data':{'ap_ssid':'FluxScope-ddeeff','ap_password':'FluxScope-Setup','ap_ip':'192.168.4.1','sta_ip':'192.168.43.5','sta_connected':True,'hostname':'fluxscope-ddeeff.local'},'fail':False,'delay':False,'deny':False}
blocked=threading.Event();release=threading.Event()
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_POST(self):self.reply(200,b'{}','application/json')
 def reply(self,code,raw,mime):
  try:self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
  except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
 def do_GET(self):
  path=urlsplit(self.path).path
  if path=='/api/mobile/share':
   data=dict(state['data']);deny=state['deny'];fail=state['fail']
   if state['delay']:state['delay']=False;blocked.set();release.wait(8)
   return self.reply(403 if deny else 503 if fail else 200,b'DEVICE_AUTH_REQUIRED' if deny else b'unavailable' if fail else json.dumps(data).encode(),'application/json')
  if path=='/api/device/status':return self.reply(200,b'{"wifi":true,"cloud":false}','application/json')
  if path=='/api/mobile/state':return self.reply(200,b'{"password_set":true,"via_ap":true,"authenticated":false}','application/json')
  file=ROOT/'web/portal'/('index.html' if path=='/' else path.lstrip('/'))
  if not file.resolve().is_relative_to((ROOT/'web/portal').resolve()) or not file.is_file():return self.reply(404,b'not found','text/plain')
  return self.reply(200,file.read_bytes(),{'.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css'}.get(file.suffix,'text/plain'))

server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();origin='http://127.0.0.1:'+str(server.server_port)
def decode(page,selector,expected):
 image=Image.open(io.BytesIO(page.locator(selector).screenshot()))
 result=zxingcpp.read_barcode(image)
 assert result is not None and result.text==expected,(selector,result)
def geometry(page):
 data=page.evaluate('''()=>{const boxes=[...document.querySelectorAll('.share-card,.qr-frame,.share-heading,.share-modes,button,a')].filter(e=>e.getClientRects().length).map(e=>{let r=e.getBoundingClientRect();return {tag:e.tagName,id:e.id,l:r.left,r:r.right,w:r.width,h:r.height};});return {width:innerWidth,scroll:document.documentElement.scrollWidth,boxes};}''')
 assert data['scroll']<=data['width']+1,data
 for box in data['boxes']:
  assert box['l']>=-1 and box['r']<=data['width']+1,box
  if box['tag']=='BUTTON':assert box['w']>=43.99 and box['h']>=43.99,box
 return data
results=[]
try:
 with sync_playwright() as p:
  engines=os.environ.get('QR_BROWSERS','chromium').split(',')
  for engine in engines:
   browser=getattr(p,engine).launch(timeout=20000);context=browser.new_context(viewport={'width':1440,'height':1000});page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   context.add_init_script("const interval=window.setInterval;window.setInterval=(fn,ms,...args)=>{if(ms===300000){window.__sharePoll=()=>fn(...args);window.__sharePollMs=ms;return 123456;}return interval(fn,ms,...args)}")
   page.goto(origin+'/');page.get_by_role('link',name='扫码访问',exact=True).click();expect(page.locator('#lan-qr svg')).to_be_visible()
   decode(page,'#lan-qr','http://192.168.43.5/mobile.html')
   # Background refresh must leave status, focus, and rendered QR nodes stable.
   expect(page.locator('#share-status')).to_have_text('地址已更新')
   assert page.evaluate('window.__sharePollMs')==300000
   page.evaluate("window.__qrNode=document.querySelector('#lan-qr svg');window.__statusChanges=[];window.__statusWatch=new MutationObserver(rows=>window.__statusChanges.push(...rows.map(r=>r.type)));window.__statusWatch.observe(document.querySelector('#share-status'),{childList:true,characterData:true,subtree:true});")
   page.locator('#share-refresh').focus()
   state['delay']=True;blocked.clear();release.clear()
   page.evaluate('window.__sharePoll()');assert blocked.wait(2)
   expect(page.locator('#share-status')).to_have_text('地址已更新')
   expect(page.locator('#share-refresh')).to_be_enabled();expect(page.locator('#share-refresh')).to_be_focused()
   release.set();page.wait_for_function("document.querySelector('#share-refresh').disabled===false")
   page.wait_for_timeout(200)
   assert page.evaluate("window.__statusChanges.length===0 && window.__qrNode===document.querySelector('#lan-qr svg')")
   # Unrelated API metadata must not rebuild valid codes or clear copy feedback.
   state['data']['uptime_ms']=87654
   page.evaluate("document.querySelector('#copy-status').textContent='地址已复制';window.__sharePoll()")
   page.wait_for_timeout(200)
   assert page.evaluate("window.__qrNode===document.querySelector('#lan-qr svg') && window.__statusChanges.length===0")
   expect(page.locator('#copy-status')).to_have_text('地址已复制');state['data'].pop('uptime_ms')
   page.evaluate('window.__statusWatch.disconnect()')
   assert '另一部手机' not in page.locator('body').inner_text()
   expect(page.locator('.share-heading p')).to_have_text('让移动设备连接并打开设备网页。')
   page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{window.__copied=value}}})")
   page.get_by_role('button',name='复制设备无线地址').click();expect(page.locator('#copy-status')).to_have_text('地址已复制');assert page.evaluate('window.__copied')=='http://192.168.43.5/mobile.html'
   for width in [320,375,680,768,1024,1440]:
    page.set_viewport_size({'width':width,'height':950})
    for label,panel in [('同一网络','lan'),('设备热点','ap')]:
     page.get_by_role('button',name=label,exact=True).click();geometry(page)
     if panel=='ap':
      a,b=page.locator('#ap-panel .share-card').evaluate_all('nodes=>nodes.map(n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
      if width>680:
       assert abs(a['y']-b['y'])<0.1 and abs(a['height']-b['height'])<0.1,(width,a,b)
       # Read both QR positions in one layout frame while the shared panel may animate.
       qa,qb=page.locator('#ap-panel .qr-frame').evaluate_all('nodes=>nodes.map(n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
       assert abs(qa['y']-qb['y'])<0.1,(width,qa,qb)
      else:assert b['y']>=a['y']+a['height']+15.9,(width,a,b)
      expect(page.locator('#ap-panel')).to_contain_text('扫描此码，在设备提示中确认连接。')
     page.screenshot(path=str(OUT/f'{engine}-{panel}-{width}.png'),full_page=True)
    decode(page,'#ap-wifi-qr','WIFI:T:WPA;S:FluxScope-ddeeff;P:FluxScope-Setup;;');decode(page,'#ap-page-qr','http://192.168.4.1/mobile.html')
   page.set_viewport_size({'width':1440,'height':1000});page.evaluate("document.documentElement.style.zoom='2'");geometry(page);page.evaluate("document.documentElement.style.zoom=''")
   # Both modified entry headers remain usable at all required widths.
   for entry in ['/', '/network.html']:
    probe=context.new_page();probe.goto(origin+entry)
    for width in [320,375,680,768,1024,1440]:
     probe.set_viewport_size({'width':width,'height':950})
     assert probe.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
     expect(probe.get_by_role('link',name='扫码访问',exact=True)).to_be_visible()
    probe.close()
   # Network change removes the old destination, does not change the AP workflow.
   page.get_by_role('button',name='同一网络',exact=True).click();state['data'].update(sta_connected=False,sta_ip='192.168.43.5');page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#lan-qr')).to_be_hidden();expect(page.locator('#lan-state')).to_contain_text('尚未连接');assert not page.locator('#lan-address').get_attribute('href')
   page.get_by_role('button',name='设备热点',exact=True).click();decode(page,'#ap-page-qr','http://192.168.4.1/mobile.html')
   state['data'].update(sta_connected=True,sta_ip='192.168.43.77');page.get_by_role('button',name='同一网络',exact=True).click();page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#lan-address')).to_have_text('http://192.168.43.77/mobile.html');decode(page,'#lan-qr','http://192.168.43.77/mobile.html')
   state['fail']=True;page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#share-status')).to_contain_text('HTTP 503');expect(page.locator('#lan-qr')).to_be_hidden();expect(page.locator('#lan-copy')).to_be_disabled()
   state['fail']=False;page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#lan-qr')).to_be_visible()
   # A delayed old request cannot restore old addresses after disconnect/recovery.
   state['delay']=True;blocked.clear();release.clear();page.get_by_role('button',name='刷新访问地址').click();assert blocked.wait(2)
   page.evaluate("dispatchEvent(new Event('offline'))");expect(page.locator('#lan-qr')).to_be_hidden();state['data']['sta_ip']='192.168.43.88';page.evaluate("dispatchEvent(new Event('online'))");expect(page.locator('#lan-address')).to_have_text('http://192.168.43.88/mobile.html');release.set();page.wait_for_timeout(150);expect(page.locator('#lan-address')).to_have_text('http://192.168.43.88/mobile.html')
   # Invalid device addresses are rejected, not encoded into a foreign destination.
   state['data']['sta_ip']='https://invalid.example/';page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#share-status')).to_contain_text('地址无效');expect(page.locator('#lan-qr')).to_be_hidden();state['data']['sta_ip']='192.168.43.88';page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#lan-qr')).to_be_visible()
   # The HTTP-device fallback copies exactly the shown address and restores focus.
   page.evaluate("Object.defineProperty(window,'isSecureContext',{configurable:true,value:false});document.execCommand=()=>{window.__fallback=document.activeElement.value;return true}")
   page.get_by_role('button',name='复制设备无线地址').focus();page.keyboard.press('Enter');expect(page.locator('#copy-status')).to_have_text('地址已复制');assert page.evaluate('window.__fallback')=='http://192.168.43.88/mobile.html';expect(page.locator('#lan-copy')).to_be_focused();assert page.locator('textarea').count()==0
   # QR dependency failure leaves a truthful address and working copy control.
   page.route('**/qrcode.js',lambda route:route.abort());page.reload();expect(page.locator('#share-status')).to_contain_text('组件未加载');expect(page.locator('#lan-address')).to_be_visible();expect(page.locator('#lan-copy')).to_be_enabled();expect(page.locator('#lan-qr')).to_be_hidden();page.get_by_role('button',name='刷新访问地址').click();expect(page.locator('#share-status')).to_contain_text('组件未加载');page.unroute('**/qrcode.js');page.reload();expect(page.locator('#lan-qr')).to_be_visible()
   state['deny']=True;page.get_by_role('button',name='刷新访问地址').click();page.wait_for_url('**/mobile.html');expect(page.locator('#login')).to_be_visible();state['deny']=False
   # Phone enters through the real network page, not just a shrunk desktop page.
   phone=browser.new_context(viewport={'width':375,'height':812},has_touch=True,user_agent='Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36');mobile=phone.new_page();mobile.goto(origin+'/network.html');mobile.get_by_role('link',name='扫码访问',exact=True).tap();expect(mobile.locator('#lan-qr')).to_be_visible();mobile.get_by_role('button',name='设备热点',exact=True).tap();geometry(mobile);decode(mobile,'#ap-wifi-qr','WIFI:T:WPA;S:FluxScope-ddeeff;P:FluxScope-Setup;;');mobile.screenshot(path=str(OUT/f'{engine}-phone-hotspot.png'),full_page=True)
   mobile.set_viewport_size({'width':812,'height':375});geometry(mobile);mobile.set_viewport_size({'width':1440,'height':1000});geometry(mobile);mobile.set_viewport_size({'width':375,'height':812});geometry(mobile)
   assert not errors,errors;results.append({'engine':engine,'result':'PASS','widths':[320,375,680,768,1024,1440],'qr_decode':'ZXing actual rendered PNG','state':'synthetic device APIs; not Android radio'});phone.close();context.close();browser.close();state['data']['sta_ip']='192.168.43.5'
finally:release.set();server.shutdown();server.server_close()
(OUT/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8');print(json.dumps(results))
