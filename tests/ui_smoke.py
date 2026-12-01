"""Visual and browser-worker smoke checks using a simulated device, not physical ESP32."""
import json,threading,tempfile,subprocess,sys,time,os,socket
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
class Device(SimpleHTTPRequestHandler):
 def __init__(self,*a,**k):super().__init__(*a,directory=str(ROOT/'firmware/web_image'),**k)
 def log_message(self,*a):pass
 def send(self,v):
  b=json.dumps(v).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):
  if self.path=='/api/device/status':return self.send({'wifi':False,'cloud':False,'brightness':25,'led':'待机','color':'#e3bf26'})
  if self.path=='/api/wifi/scan':return self.send({'networks':[{'ssid':'TEST-NETWORK','rssi':-48}]})
  if self.path=='/api/hub/resources':return self.send({'models':[],'weights':[],'datasets':[]})
  return super().do_GET()
 def do_POST(self):self.rfile.read(int(self.headers.get('Content-Length',0)));return self.send({'ok':True})
if __name__=='__main__':
 report={'status':'RUNNING','boundary':'headless Chromium, mock ESP32 APIs, original browser worker; not physical device','checks':[]};server=ThreadingHTTPServer(('127.0.0.1',0),Device);threading.Thread(target=server.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(server.server_port);errors=[]
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True,executable_path=os.environ.get('FLUXSCOPE_BROWSER') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),args=['--no-sandbox']);page=browser.new_page(viewport={'width':1366,'height':768});page.on('pageerror',lambda e:errors.append(str(e)));page.goto(base);page.get_by_text('设备在线',exact=True).wait_for(timeout=5000);assert page.get_by_role('link',name='打开网络管理').count()==1;report['checks'].append('portal loads and status refreshes');page.screenshot(path=str(ROOT/'reports/portal_preview.png'))
   page.get_by_role('link',name='打开网络管理').click();page.locator('#scan').click();page.get_by_text('TEST-NETWORK',exact=False).wait_for(timeout=5000);page.get_by_role('button',name='选择',exact=True).click();assert page.locator('#ssid').input_value()=='TEST-NETWORK';report['checks'].append('network scan/select UI');page.screenshot(path=str(ROOT/'reports/network_preview.png'))
   page.goto(base+'/fluxscope/');page.locator('#demoRun').wait_for(timeout=10000);page.locator('#demoRun').click();page.wait_for_function("document.querySelector('#pointCounter') && Number(document.querySelector('#pointCounter').textContent)>0",timeout=20000);report['checks'].append('browser worker demo generated live predictions');page.screenshot(path=str(ROOT/'reports/browser_preview.png'));browser.close()
  if errors:raise RuntimeError('; '.join(errors))
  report['status']='PASS'
 except Exception as e:report.update(status='FAIL',error=str(e));raise
 finally:server.shutdown();server.server_close();report['page_errors']=errors;(ROOT/'reports/ui_smoke.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(report,flush=True)
