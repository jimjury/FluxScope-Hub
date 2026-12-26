"""Visible management flows over synthetic device HTTP; real C policy is tested separately."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
import copy,json,threading,os,re,time
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reports/device-access';OUT.mkdir(parents=True,exist_ok=True)
BASE={'uptime_ms':120000,'ap_capacity':2,'block_capacity':16,'policy_healthy':True,'clients':[{'mac':'02:01:02:03:04:05','ip':'192.168.4.2','connection_id':11,'observed_ms':1000,'blocked':False},{'mac':'02:06:07:08:09:0A','ip':'','connection_id':12,'observed_ms':2000,'blocked':False}],'sessions':[{'id':'a'*16,'client':'Android 浏览器','ip':'192.168.4.2','source':'ap','mac':'02:01:02:03:04:05','created_ms':1000,'last_ms':115000,'expires_ms':3601000},{'id':'b'*16,'client':'Windows 浏览器','ip':'192.168.43.2','source':'lan','created_ms':3000,'last_ms':110000,'expires_ms':3603000},{'id':'c'*16,'client':'Android 浏览器','ip':'192.168.4.3','source':'ap','mac':'02:06:07:08:09:0A','created_ms':2000,'last_ms':110000,'expires_ms':3602000}],'blocked':[]}
state={'data':copy.deepcopy(BASE),'guest':False,'fail_get':False,'fail_post':False,'partial':False};calls=[]
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def reply(self,status,raw,mime='application/json'):
  try:self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
  except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
 def do_GET(self):
  path=urlsplit(self.path).path
  if path=='/api/device/clients':
   if state['guest']:return self.reply(403,b'DEVICE_USB_ONLY')
   if state['fail_get']:return self.reply(503,b'DEVICE_CLIENTS_UNAVAILABLE')
   return self.reply(200,json.dumps(state['data']).encode())
  if path=='/api/device/status':return self.reply(200,b'{"wifi":true,"cloud":false}')
  file=ROOT/'web/portal'/('index.html' if path=='/' else path.lstrip('/'))
  if not file.resolve().is_relative_to((ROOT/'web/portal').resolve()) or not file.is_file():return self.reply(404,b'not found','text/plain')
  return self.reply(200,file.read_bytes(),{'.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css'}.get(file.suffix,'text/plain'))
 def do_POST(self):
  if urlsplit(self.path).path!='/api/device/clients':return self.reply(200,b'{}')
  body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));calls.append(body)
  if state['guest']:return self.reply(403,b'DEVICE_USB_ONLY')
  if state['fail_post']:return self.reply(503,'DEVICE_POLICY_WRITE_FAILED: 保存失败'.encode())
  assert body['confirm']=='manage-device';data=state['data'];action=body['action'];mac=body.get('mac')
  if action=='revoke':data['sessions']=[x for x in data['sessions'] if x['id']!=body['id']]
  if action in ('disconnect','block'):
   target=next((x for x in data['clients'] if x['mac']==mac and x['connection_id']==body['connection_id']),None)
   if not target:return self.reply(409,'DEVICE_CONNECTION_CHANGED: 连接已变化，请刷新后重新选择。'.encode())
   if action=='block':data['blocked'].append({'mac':mac,'label':body.get('label','')});target['blocked']=True
   if state['partial'] and action=='block':return self.reply(503,'DEVICE_BLOCK_SAVED_DISCONNECT_FAILED: 阻止规则已保存，本次断开未确认，请刷新核对。'.encode())
   data['clients']=[x for x in data['clients'] if x['mac']!=mac];data['sessions']=[x for x in data['sessions'] if not(x['source']=='ap' and (x.get('mac')==mac or not x.get('mac')))]
  if action=='unblock':data['blocked']=[x for x in data['blocked'] if x['mac']!=mac]
  if action=='reset_policy':data['policy_healthy']=True;data['blocked']=[]
  return self.reply(200,b'{"ok":true}')
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();origin='http://127.0.0.1:'+str(server.server_port)
def refresh(page):page.get_by_role('button',name='刷新连接列表',exact=True).click();expect(page.locator('#clients-status')).to_have_text('连接状态已更新')
def choose(page,kind):page.locator('#tab-'+kind).click()
def geometry(page):
 result=page.evaluate('''()=>{const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';const nodes=[...document.querySelectorAll('button,.device-row,.device-tabs,dialog[open],input')].filter(visible);return {w:innerWidth,scroll:document.documentElement.scrollWidth,boxes:nodes.map(e=>{const b=e.getBoundingClientRect();return {id:e.id,tag:e.tagName,x:b.left,r:b.right,w:b.width,h:b.height}})};}''')
 assert result['scroll']<=result['w']+1,result
 for b in result['boxes']:
  assert b['x']>=-1 and b['r']<=result['w']+1,b
  if b['tag']=='BUTTON':assert b['w']>=43.99 and b['h']>=43.99,b
results=[]
try:
 with sync_playwright() as p:
  for engine in os.environ.get('DEVICE_BROWSERS','chromium').split(','):
   state.update(data=copy.deepcopy(BASE),guest=False,fail_get=False,fail_post=False,partial=False);calls.clear();browser=getattr(p,engine).launch(timeout=20000);context=browser.new_context(viewport={'width':1440,'height':1000});page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(origin+'/network.html');page.get_by_role('link',name='连接设备',exact=True).click();expect(page.locator('#clients-list .device-row')).to_have_count(2)
   for width in [320,375,680,768,1024,1440]:
    page.set_viewport_size({'width':width,'height':950})
    for key in ['clients','sessions','blocked']:
     choose(page,key);geometry(page);assert page.locator('#tab-'+key).evaluate("e=>getComputedStyle(e).color!==getComputedStyle(e).backgroundColor");page.screenshot(path=str(OUT/f'{engine}-{key}-{width}.png'),full_page=True)
   choose(page,'sessions');first=page.locator('#sessions-list .device-row').first;first.locator('summary').click();refresh(page);expect(first.locator('details')).to_have_attribute('open','')
   button=first.get_by_role('button',name='退出登录');button.click();expect(page.locator('#device-confirm')).to_be_visible();page.locator('#confirm-close').click();assert len(calls)==0;expect(button).to_be_focused();button.click();page.keyboard.press('Escape');assert not page.locator('#device-confirm').is_visible() and not calls
   button.focus();page.keyboard.press('Enter');page.locator('#confirm-submit').click();expect(page.locator('#sessions-list .device-row')).to_have_count(2);assert calls[-1]['id']=='a'*16 and len(state['data']['clients'])==2
   # A stale association nonce must not disconnect a later connection.
   choose(page,'clients');state['data']['clients'][0]['connection_id']=99;page.locator('#clients-list .device-row').first.get_by_role('button',name='断开',exact=True).click();page.locator('#confirm-submit').click();expect(page.locator('#clients-status')).to_contain_text('连接已变化');assert len(state['data']['clients'])==2
   # Cancel and oversized labels have no mutation; valid block persists in next GET.
   row=page.locator('#clients-list .device-row').first;row.get_by_role('button',name='阻止',exact=True).click();page.locator('#block-label').fill('测'*17);before=len(calls);page.locator('#confirm-submit').click();assert len(calls)==before;page.locator('#block-label').fill('测试手机');page.screenshot(path=str(OUT/f'{engine}-block-confirm.png'),full_page=True);geometry(page);page.locator('#confirm-submit').click();expect(page.locator('#clients-list .device-row')).to_have_count(1);assert state['data']['blocked'][0]['label']=='测试手机' and len(state['data']['sessions'])==2
   choose(page,'blocked');expect(page.locator('#blocked-list')).to_contain_text('测试手机');page.reload();expect(page.locator('#count-blocked')).to_have_text('1');choose(page,'blocked');page.get_by_role('button',name='解除阻止',exact=True).click();page.locator('#confirm-cancel').click();assert len(state['data']['blocked'])==1;page.get_by_role('button',name='解除阻止',exact=True).click();page.locator('#confirm-submit').click();expect(page.locator('#blocked-list .device-empty')).to_be_visible();assert len(state['data']['clients'])==1 and len(state['data']['sessions'])==2
   # An error is not represented as success; read failure disables stale actions.
   choose(page,'clients');state['partial']=True;page.get_by_role('button',name='阻止',exact=True).click();page.locator('#confirm-submit').click();expect(page.locator('#clients-status')).to_contain_text('规则已保存');expect(page.locator('#clients-list')).to_contain_text('断开待核对');state['partial']=False
   state['fail_get']=True;page.get_by_role('button',name='刷新连接列表',exact=True).click();expect(page.locator('#clients-status')).to_contain_text('上次读取结果');expect(page.locator('#clients-list button').first).to_be_disabled();page.screenshot(path=str(OUT/f'{engine}-stale-error.png'),full_page=True);state['fail_get']=False;refresh(page)
   state['data']['policy_healthy']=False;state['data']['blocked']=[];refresh(page);expect(page.locator('#policy-error')).to_be_visible();expect(page.locator('#count-blocked')).to_have_text('—');choose(page,'blocked');expect(page.locator('#blocked-list')).to_contain_text('尚未确认');choose(page,'clients');state['fail_post']=True;page.get_by_role('button',name='重置阻止名单',exact=True).click();page.locator('#confirm-submit').click();expect(page.locator('#clients-status')).to_contain_text('保存失败');assert not state['data']['policy_healthy'];state['fail_post']=False;page.get_by_role('button',name='重置阻止名单',exact=True).click();page.locator('#confirm-submit').click();expect(page.locator('#policy-error')).to_be_hidden();assert len(state['data']['clients'])==1
   # Ordinary disconnect removes the AP client and only its associated session.
   page.get_by_role('button',name='断开',exact=True).click();page.locator('#confirm-submit').click();expect(page.locator('#clients-list .device-empty')).to_be_visible();assert len(state['data']['sessions'])==1 and state['data']['sessions'][0]['source']=='lan'
   # The known rule limit disables only adding, with a visible recovery path.
   state['data']['clients']=copy.deepcopy(BASE['clients']);state['data']['blocked']=[{'mac':'02:AA:BB:CC:DD:'+format(i,'02X'),'label':'规则 '+str(i)} for i in range(16)];refresh(page);choose(page,'clients');expect(page.locator('#block-limit-note')).to_be_visible();expect(page.get_by_role('button',name='阻止',exact=True).first).to_be_disabled();expect(page.get_by_role('button',name='断开',exact=True).first).to_be_enabled()
   # Long names are text, never markup; desktop zoom and actual touch entry.
   state['data']['blocked']=[{'mac':'02:22:33:44:55:66','label':'<img src=x onerror=alert(1)> 长备注'}];refresh(page);choose(page,'blocked');assert page.locator('#blocked-list img').count()==0;page.set_viewport_size({'width':1440,'height':1000});page.evaluate("document.documentElement.style.zoom='2'");geometry(page);page.evaluate("document.documentElement.style.zoom=''")
   phone=browser.new_context(viewport={'width':375,'height':812},has_touch=True,user_agent='Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36');mobile=phone.new_page();state['guest']=True;mobile.goto(origin+'/network.html');mobile.get_by_role('link',name='连接设备',exact=True).tap();expect(mobile.locator('#usb-help')).to_be_visible();expect(mobile.locator('#device-controls')).to_be_hidden();geometry(mobile);mobile.screenshot(path=str(OUT/f'{engine}-phone-usb-required.png'),full_page=True);state['guest']=False
   mobile.get_by_role('button',name='刷新连接列表',exact=True).tap();expect(mobile.locator('#device-controls')).to_be_visible();mobile.locator('#tab-blocked').tap();geometry(mobile);mobile.get_by_role('button',name='解除阻止',exact=True).tap();geometry(mobile);assert mobile.locator('#confirm-close').evaluate("e=>!CSS.supports('-webkit-tap-highlight-color','transparent')||getComputedStyle(e).getPropertyValue('-webkit-tap-highlight-color').replace(/\\s/g,'')==='rgba(0,0,0,0)'");mobile.screenshot(path=str(OUT/f'{engine}-phone-confirm.png'),full_page=True);mobile.locator('#confirm-close').tap();mobile.set_viewport_size({'width':812,'height':375});geometry(mobile);mobile.set_viewport_size({'width':1440,'height':1000});geometry(mobile);mobile.set_viewport_size({'width':375,'height':812});geometry(mobile)
   # Permissions are enforced again on POST even if the dialog was opened earlier.
   mobile.get_by_role('button',name='解除阻止',exact=True).tap();state['guest']=True;before=len(state['data']['blocked']);mobile.locator('#confirm-submit').tap();expect(mobile.locator('#usb-help')).to_be_visible();assert len(state['data']['blocked'])==before;state['guest']=False
   assert not errors,errors;results.append({'engine':engine,'status':'PASS','widths':[320,375,680,768,1024,1440],'data':'synthetic HTTP device state','hardware':'not tested'});phone.close();context.close();browser.close()
finally:server.shutdown();server.server_close()
(OUT/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8');print(json.dumps(results))
