"""100000-row synthetic SD import, actual UI/GRU run and ZIP export; no hardware performance claim."""
import hashlib,json,csv,io,time,zipfile,platform
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'reports/sd-resources/scale';OUT.mkdir(parents=True,exist_ok=True)
MODEL=(ROOT/'runtime/site/demo/model.flux.json').read_text()
DATA='特征 A,特征 B\n'+'0.1,0.2\n'*100000
class Handler(SimpleHTTPRequestHandler):
 def translate_path(self,path):
  path=urlsplit(path).path
  return str(ROOT/'runtime/site'/path.removeprefix('/fluxscope/'))
 def do_POST(self):
  n=int(self.headers.get('Content-Length','0'));self.rfile.read(n)
  self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'{}')
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
try:
 with sync_playwright() as pw:
  browser=pw.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
  errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/')
  page.wait_for_function("typeof S!=='undefined' && !!window.FluxSDBridge && !document.documentElement.classList.contains('workbench-loading')")
  begin=time.monotonic()
  page.evaluate("""async ({model,data,modelHash,dataHash})=>{
   const result=await FluxSDBridge.importResources({
    model:{meta:{id:'model',name:'scale-model.flux.json',path:'models/scale.flux.json',sha256:modelHash},blob:new Blob([model])},
    data:{meta:{id:'data',name:'scale-data.csv',path:'datasets/scale.csv',sha256:dataHash,input_kind:'normalized'},blob:new Blob([data])}
   });
   S.catalog=await api('/api/catalog');renderModels(result.model.id);renderCollections('SD 卡');renderWeights(result.weight.id);
   refreshDatasetGroups('custom');renderDatasets(result.dataset.id);renderLibrary();
  }""",{'model':MODEL,'data':DATA,'modelHash':hashlib.sha256(MODEL.encode()).hexdigest(),'dataHash':hashlib.sha256(DATA.encode()).hexdigest()})
  imported=time.monotonic()
  page.locator('#trustedModel').check()
  page.evaluate("document.getElementById('speedRange').value='6';document.getElementById('speedRange').dispatchEvent(new Event('input'))")
  page.click('#startBtn')
  page.wait_for_function("S.summary?.status==='completed' && !S.active",timeout=180000)
  completed=time.monotonic()
  metrics=page.evaluate("""()=>{
   if(S.points.length!==100000||S.summary.processed!==100000)throw Error('Not all rows processed');
   if(![0,50000,99999].every(i=>Number.isFinite(S.points[i].prediction)))throw Error('Invalid prediction');
   return {processed:S.points.length,inference_total_seconds:S.summary.inference_total_seconds,inference_mean_ms:S.summary.inference_mean_ms};
  }""")
  with page.expect_download(timeout=60000) as download:
   page.evaluate("""async()=>{
    const blob=await FluxSDBridge.exportResult(S.run),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download='scale-result.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
   }""")
  path=OUT/'scale-result.zip';download.value.save_as(path)
  with zipfile.ZipFile(path) as archive:
   assert archive.testzip() is None
   rows=sum(1 for _ in csv.DictReader(io.StringIO(archive.read('predictions.csv').decode())))
   assert rows==100000
   assert json.loads(archive.read('summary.json'))['processed']==100000
   packet=json.loads(archive.read('record.json'))
   assert hashlib.sha256(packet['record_json'].encode()).hexdigest()==packet['sha256']
   record=json.loads(packet['record_json']);assert len(record['points'])==100000
   for i in [0,50000,99999]:
    original=page.evaluate('(i)=>S.points[i]',i);saved=record['points'][i]
    assert saved['row']==i and saved['features']==original['features']
    for key in ('time','prediction','truth','error','inference_ms','is_scored','rmse','mae','scored'):
     assert saved[key]==original[key],(i,key)
   # Round-trip through the production importer; do not accept an export-only fix.
   saved_id=page.evaluate('''async text=>await FluxWorkflowUI.importResult(new File([text],'record.json',{type:'application/json'}))''',archive.read('record.json').decode())
   page.wait_for_function('S.points.length===100000 && !S.active',timeout=120000)
   assert saved_id and page.evaluate('S.points.length')==100000
   assert path.stat().st_size<=32*1024**2,'the representative SD result must remain within the device upload contract'
  page.screenshot(path=str(OUT/'complete.png'))
  assert not errors,errors
  metrics.update(import_wall_seconds=imported-begin,run_wall_seconds=completed-imported,zip_bytes=path.stat().st_size,
    environment=platform.system()+' / Chromium; public 1-hidden-unit demo GRU; no SPI/card/USB timing',
    hardware_verified=False)
  (OUT/'result.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2))
  print('PASS scale',json.dumps(metrics),flush=True)
  path.unlink() # evidence keeps metrics/screenshot; avoid shipping a large synthetic result unnecessarily
  browser.close()
finally:server.shutdown();server.server_close()
