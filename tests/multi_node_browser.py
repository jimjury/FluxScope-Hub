"""Multi-node selection and persistent per-job node binding in the ESP32 proxy UI."""
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
origin='http://hub.test'
models_a=[{'id':'M','name':'Node A GRU','original_id':'m0','signature':'sig0','features':['V','I','T'],'adapter':'builtin'}]
models_b=[{'id':'M','name':'Node B GRU','original_id':'m0','signature':'sig0','features':['V','I','T'],'adapter':'builtin'}]
weights=[{'id':'W','name':'Test weight','model_id':'m0','model_signature':'sig0','dataset':'P','temperature':25,'condition':'Cycle1','warmup':1}]
datasets=[{'id':'D','name':'Test data','dataset':'P','temperature':25,'condition':'Cycle1','kind':'normalized','columns':['V','I','T','SOC'],'rows':8,'target':'SOC'}]
nodes=[{'id':0,'name':'Node A','url':'https://node-a.test','active':True,'has_token':True},
       {'id':1,'name':'Node B','url':'https://node-b.test','active':False,'has_token':True}]
requests=[];job=None
with sync_playwright() as pw:
 browser=pw.chromium.launch()
 page=browser.new_page(viewport={'width':1360,'height':950})
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.on('dialog',lambda d:d.accept())
 def route(r):
  global job
  u=urlsplit(r.request.url);path=u.path
  if path=='/api/device/status':
   return r.fulfill(json={'cloud_url':'https://node-a.test','cloud':True,'server_count':2,'version':'1.2.1'})
  if path=='/api/device/servers':
   return r.fulfill(json={'items':nodes,'active':0,'count':2,'max':8})
  if path=='/api/hub/resources':
   server=r.request.headers.get('x-flux-server');requests.append((path,server))
   assert server in ('https://node-a.test','https://node-b.test'),server
   group=parse_qs(u.query)['group'][0]
   data={'models':models_a if server=='https://node-a.test' else models_b,'weights':weights,'datasets':datasets}[group]
   return r.fulfill(json={'bulk':True,'items':data})
  if path=='/api/hub/jobs':
   body=r.request.post_data_json;server=r.request.headers.get('x-flux-server')
   requests.append((body.get('action'),server,body.get('job')))
   assert server in ('https://node-a.test','https://node-b.test'),server
   if body['action']=='catalog':
    group=body['group'];items={'models':models_a if server=='https://node-a.test' else models_b,'weights':weights,'datasets':datasets}[group]
    return r.fulfill(json={'items':items})
   if body['action']=='node_info':
    return r.fulfill(json={'status':'online','running':3 if server.endswith('node-a.test') else 0,'queued':1 if server.endswith('node-a.test') else 0,'cpu_percent':20,'ram_percent':35})
   if body['action']=='cancel':
    assert server=='https://node-b.test' and body['job']==job
    return r.fulfill(json={'status':'stopping','job':job})
   if body['action']=='start':
    job=body['job'];assert server=='https://node-b.test'
    return r.fulfill(json={'status':'accepted','job':job})
   if body['action']=='status':
    return r.fulfill(json={'status':'running','processed':2,'total':8})
   raise AssertionError('unexpected compute action '+body['action'])
  file=ROOT/'web/portal'/path.lstrip('/')
  if not file.is_file():return r.fulfill(status=404)
  mime={'.html':'text/html','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml'}.get(file.suffix,'text/plain')
  return r.fulfill(body=file.read_bytes(),content_type=mime)
 page.route(origin+'/**',route)
 page.goto(origin+'/compute.html')
 expect(page.locator('#node-panel')).to_be_visible(timeout=15000)
 expect(page.locator('#node-select')).to_have_value('https://node-a.test')
 expect(page.locator('#model')).to_contain_text('Node A GRU',timeout=15000)
 page.locator('#node-select').select_option('https://node-b.test')
 expect(page.locator('#model')).to_contain_text('Node B GRU',timeout=15000)
 assert any(x[1]=='https://node-b.test' for x in requests if x[0]=='/api/hub/resources')
 page.locator('#compute-token').fill('compute-token')
 page.locator('#node-probe').click()
 expect(page.locator('#node-status')).to_contain_text('运行 0',timeout=15000)
 page.locator('#node-auto').click()
 expect(page.locator('#node-status')).to_contain_text('已选择 Node B',timeout=20000)
 assert any(x[0]=='node_info' and x[1]=='https://node-a.test' for x in requests),requests
 assert any(x[0]=='node_info' and x[1]=='https://node-b.test' for x in requests),requests
 expect(page.locator('#model')).to_contain_text('Node B GRU',timeout=15000)
 page.locator('#connect-compute').click()
 expect(page.locator('#start')).to_be_enabled(timeout=15000)
 page.locator('#start').click()
 expect(page.locator('#message')).to_contain_text('任务已提交',timeout=15000)
 page.wait_for_function("!!localStorage.getItem('fluxscope-remote-job') && JSON.parse(localStorage.getItem('fluxscope-job-binding-v2'))[localStorage.getItem('fluxscope-remote-job')]?.node==='https://node-b.test'",timeout=15000)
 assert any(x[0]=='start' and x[1]=='https://node-b.test' for x in requests),requests
 saved=page.evaluate("localStorage.getItem('fluxscope-remote-job')")
 page.reload()
 expect(page.locator('#node-select')).to_have_value('https://node-b.test',timeout=15000)
 expect(page.locator('#job-id')).to_have_value(saved)
 page.locator('#resume').click()
 page.wait_for_function("document.querySelector('#message').textContent.includes('running')",timeout=15000)
 assert any(x[0]=='status' and x[1]=='https://node-b.test' and x[2]==saved for x in requests),requests
 page.locator('#cancel').click()
 expect(page.locator('#message')).to_contain_text('已请求停止',timeout=15000)
 assert any(x[0]=='cancel' and x[1]=='https://node-b.test' and x[2]==saved for x in requests),requests
 page.locator('#node-select').select_option('https://node-a.test')
 expect(page.locator('#model')).to_contain_text('Node A GRU',timeout=15000)
 page.locator('#resume').click()
 expect(page.locator('#message')).to_contain_text('此任务属于 https://node-b.test',timeout=15000)
 assert not any(x[0]=='status' and x[1]=='https://node-a.test' for x in requests),requests
 assert not errors,errors
 browser.close()
 print('PASS: active node defaults correctly, explicit node switch routes catalog/start, job binding survives reload and resume remains pinned to original node',flush=True)
