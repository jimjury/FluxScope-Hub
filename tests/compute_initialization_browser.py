"""Real portal scripts with a deliberately delayed device API; no real cloud job is submitted."""
from pathlib import Path
from threading import Thread, Event
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import json,os
ROOT=Path(__file__).resolve().parents[1];gate=Event();entered=Event();actions=[]
job='abcdef0123456789abcdef0123456789'
groups={'models':[{'id':'m','original_id':'m','signature':'s','name':'Fixture GRU','features':['x'],'adapter':'builtin'}],'weights':[{'id':'w','model_id':'m','model_signature':'s','name':'Original weight'}],'datasets':[{'id':'d','name':'Fixture data','kind':'normalized','columns':['x'],'rows':2}]}
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,body):
  raw=json.dumps(body).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  path=urlsplit(self.path).path
  if path=='/api/device/status':
   entered.set();assert gate.wait(20);return self.send({'cloud_url':'https://node.test','cloud':False,'server_count':1})
  if path=='/api/device/servers':return self.send({'items':[{'id':0,'url':'https://node.test','name':'Fixture node','active':True,'has_token':False}],'count':1})
  return super().do_GET()
 def translate_path(self,path):return str(ROOT/'web/portal'/urlsplit(path).path.lstrip('/'))
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or b'{}')
  if self.path=='/api/hub/jobs':
   action=body['action'];actions.append(action);assert body['compute_token']=='fixture-compute-token' and self.headers['X-Flux-Server']=='https://node.test'
   if action=='catalog':return self.send({'items':groups[body['group']]})
   assert body['job']==job
   if action=='status':return self.send({'status':'completed','processed':2,'total':2})
   if action=='result':return self.send({'status':'completed','full_rows':2,'chart_stride':1,'points':[],'features':[],'outputs':[],'metrics':{'RMSE':0},'full_available':False})
   raise AssertionError('No new execution is allowed: '+action)
  return self.send({})
def main():
 # A loopback alias keeps the real client in ESP32 proxy mode without changing DNS/hosts.
 server=ThreadingHTTPServer(('127.0.0.2',0),Handler);Thread(target=server.serve_forever,daemon=True).start();errors=[]
 try:
  with sync_playwright() as pw:
   browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();p=browser.new_page(viewport={'width':375,'height':812});p.on('pageerror',lambda e:errors.append(str(e)));url=f'http://127.0.0.2:{server.server_port}/compute.html?job={job}'
   p.goto(url,wait_until='domcontentloaded');assert entered.wait(5)
   for ident in ('resume','compute-token','connect-compute','node-select','node-probe','node-auto','forget-compute'):expect(p.locator('#'+ident)).to_be_disabled()
   assert not actions;gate.set();expect(p.locator('#compute-token')).to_be_enabled(timeout=15000);p.locator('#compute-token').fill('fixture-compute-token');p.click('#connect-compute');expect(p.locator('#start')).to_be_enabled();p.click('#resume');p.wait_for_function('!!result&&!polling&&!busy',timeout=15000)
   assert actions.count('status')==2 and actions.count('result')==1;assert p.evaluate('JSON.parse(localStorage.getItem("fluxscope-job-binding-v2"))[document.getElementById("job-id").value].node')=='https://node.test'
   gate.clear();entered.clear();before=len(actions);p.reload(wait_until='domcontentloaded');assert entered.wait(5)
   expect(p.locator('#resume')).to_be_disabled();expect(p.locator('#forget-compute')).to_be_disabled();assert len(actions)==before
   gate.set();expect(p.locator('#compute-token')).to_have_value('fixture-compute-token');expect(p.locator('#resume')).to_be_enabled(timeout=15000);p.click('#resume');p.wait_for_function('!!result&&!polling&&!busy',timeout=15000)
   assert actions.count('status')==4 and actions.count('result')==2 and not any(x in actions for x in ('start','cancel','recover'));assert '请切换原节点' not in p.locator('#message').inner_text();assert not errors,errors
   # These decorative/history helpers may fail together; the main existing entry remains independent.
   p.route('**/action-icons.js',lambda r:r.fulfill(status=503,body='Synthetic icon outage'))
   p.route('**/mobile-history.js',lambda r:r.fulfill(status=503,body='Synthetic history helper outage'))
   p.reload(wait_until='domcontentloaded');expect(p.locator('#start')).to_be_enabled(timeout=15000)
   expect(p.locator('#save-local')).to_have_text('下载本地完整结果');assert p.locator('#save-local svg').count()==0
   p.click('#resume');p.wait_for_function('!!result&&!polling&&!busy',timeout=15000)
   assert actions.count('status')==6 and actions.count('result')==3 and not any(x in actions for x in ('start','cancel','recover'))
   assert not errors,errors;browser.close()
 finally:gate.set();server.shutdown();server.server_close()
 print('PASS: delayed initial status and reload keep actions disabled until original node/token restored; exact original job queried, never resubmitted')
if __name__=='__main__':main()
