"""Generic output UI contract on actual browser/local pages; explicit synthetic UI data, not inference."""
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from functools import partial
from threading import Thread
import json
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
class Handler(SimpleHTTPRequestHandler):
 def do_GET(self):
  if self.path.startswith('/api/'):
   value={'token':'fixture','catalog':{'models':[],'weights':[],'datasets':[]},'version':'test','root':'local','envs':[],'settings':{}} if self.path.startswith('/api/bootstrap') else {}
   self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(value).encode())
  else:super().do_GET()
 def log_message(self,*a):pass

FIXTURE="() => {\n S.catalog={models:[{id:'model',name:'通用回归模型',adapter:'builtin',architecture:'GRU',features:['电压','负载','温度'],outputs:[{id:'power',label:'输出功率',unit:'W',factor:1},{id:'temperature',label:'温度',unit:'°C',factor:1}]}],weights:[{id:'weight',model_id:'model',name:'通用权重',collection:'fixture',dataset:'fixture',temperature:'25',condition:'test',warmup:2}],datasets:[{id:'data',name:'测试序列',dataset:'fixture',kind:'normalized',temperature:'25',condition:'test',rows:30,columns:['电压','负载','温度','输出功率'],target:'输出功率',target_factor:1}]};\n S.view='normalized';refreshDatasetGroups('fixture');renderDatasets('data');\n S.run='synthetic-ui';S.runModel=structuredClone(selectedModel());S.runOutputs=schema(S.runModel);S.runTargets={power:{column:'输出功率',factor:1}};\n S.requestWarmup=2;S.total=30;S.started=Date.now();S.latencyTotal=3;S.min=.1;S.max=.1;\n S.points=Array.from({length:30},(_,row)=>({row,time:row,prediction:100+row,truth:99+row,error:1,is_scored:row>=2,inference_ms:.1,features:[row/10,Math.sin(row/5),20+row/10],outputs:{power:{prediction:100+row,truth:99+row,error:1,is_scored:row>=2},temperature:{prediction:20+row/10,is_scored:false}}}));\n S.summary={status:'completed',RMSE:1,MAE:1,scored:28,processed:30};renderTargets(S.runOutputs);renderSignalBrowser();updateReadout();setStatus('completed');draw();\n}"

OUT=ROOT/'reports/v126-generic';OUT.mkdir(parents=True,exist_ok=True)
results=[]
with sync_playwright() as pw:
 browser=pw.chromium.launch()
 for edition in ('site','web'):
  server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime'/edition)));Thread(target=server.serve_forever,daemon=True).start()
  page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  try:
   page.goto('http://127.0.0.1:'+str(server.server_port)+'/');page.wait_for_function("typeof S!=='undefined' && !!S.overviewZoom && !!$('warmupCurve').onclick")
   expect(page.locator('#chartHeading')).to_have_text('预测轨迹');assert 'SOC' not in page.locator('#studioPage').inner_text()
   page.evaluate(FIXTURE);page.evaluate("$('chartEmpty').classList.add('hidden');S.seenTruth=new Set(['power']);draw()")
   expect(page.locator('#readoutTitle')).to_have_text('当前预测');assert '输出功率' in page.locator('#readoutTitle').get_attribute('title');expect(page.locator('#lcdUnit')).to_have_text('W');expect(page.locator('#rmseValue')).to_have_text('1')
   assert page.locator('#targetDisplay option[value=asPercent]').count()==0
   assert page.locator('#targetFocus option').count()==2
   assert 'SOC' not in page.locator('#studioPage').inner_text()
   # V1.2.4 compact desktop readout, rather than the later large readout card.
   assert page.locator('#lcdValue').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')<=38.1
   assert page.locator('#inputSignalNote').count()==0
   page.screenshot(path=str(OUT/(edition+'-desktop-power.png')))
   page.locator('#targetFocus').select_option('temperature');expect(page.locator('#lcdUnit')).to_have_text('°C');assert '温度' in page.locator('#readoutTitle').get_attribute('title');expect(page.locator('#truthValue')).to_have_text('—')
   expect(page.locator('#rmseValue')).to_have_text('—');expect(page.locator('#mainTruthLegend')).to_be_visible();expect(page.locator('#mainTruthLegend')).to_be_disabled()
   assert page.locator('#targetDisplay option[value=asPercent]').count()==0
   assert page.locator('#mainChart').get_attribute('aria-label')=='温度 的预测轨迹'
   page.evaluate("() => {window.axisTextCalls=[];window.originalFillText=CanvasRenderingContext2D.prototype.fillText;CanvasRenderingContext2D.prototype.fillText=function(text,x,y,width){if(String(text).startsWith('通用长目标'))axisTextCalls.push({text:String(text),measured:this.measureText(text).width,width});return originalFillText.apply(this,arguments)}}")
   page.evaluate("S.runOutputs[1].unit='W / (kg · m² · s)';S.runOutputs[1].label='通用长目标'+('LongTarget'.repeat(30));renderTargets(S.runOutputs);$('lcdValue').textContent=displayNum(1e30);fitReadout()")
   assert page.locator('#readoutTitle').get_attribute('title') and page.locator('#readoutTitle').inner_text()=='当前预测'
   page.wait_for_function('axisTextCalls.length>0')
   assert page.evaluate("axisTextCalls.every(x=>x.text.endsWith('…') && x.measured<=x.width+1)")
   page.evaluate("() => {CanvasRenderingContext2D.prototype.fillText=originalFillText}")
   for width in (320,375,680,768,1024,1440):
    page.set_viewport_size({'width':width,'height':900})
    try:page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
    except Exception:
     page.screenshot(path=str(OUT/(edition+'-'+str(width)+'-overflow.png')),full_page=True)
     print(edition,width,page.evaluate("Array.from(document.querySelectorAll('body *')).filter(e=>e.getBoundingClientRect().right>innerWidth+2).slice(0,12).map(e=>({tag:e.tagName,id:e.id,classes:e.className,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right}))"),flush=True)
     raise
    assert page.locator('.readout-card').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    assert page.locator('#lcdUnit').get_attribute('title')=='W / (kg · m² · s)'
    if edition=='site' and width in (375,768):page.screenshot(path=str(OUT/(edition+'-'+str(width)+'-long-target.png')),full_page=True)
   page.set_viewport_size({'width':1440,'height':900})
   page.evaluate("S.runOutputs.push({id:'ratio',label:'完成率',unit:'%',factor:100});S.points.forEach(p=>p.outputs.ratio={prediction:74.5,truth:73.5,error:1,is_scored:true});S.runTargets.ratio={column:'完成率',factor:100};S.summary.target_metrics={power:{RMSE:1,MAE:1,scored:28},ratio:{RMSE:1,MAE:1,scored:28}};renderTargets(S.runOutputs)")
   page.locator('#targetFocus').select_option('ratio')
   expect(page.locator('#targetDisplay')).to_have_value('raw');expect(page.locator('#lcdValue')).to_have_text('0.745')
   assert page.locator('#targetDisplay option').count()==2
   page.locator('#targetDisplay').select_option('declared')
   expect(page.locator('#lcdUnit')).to_have_text('%');expect(page.locator('#lcdValue')).to_have_text('74.5')
   page.locator('#targetDisplay').select_option('raw');expect(page.locator('#lcdValue')).to_have_text('0.745');expect(page.locator('#lcdUnit')).to_have_text('')
   page.locator('#targetFocus').select_option('power');expect(page.locator('#lcdUnit')).to_have_text('W');expect(page.locator('#lcdValue')).to_have_text('129');expect(page.locator('#rmseValue')).to_have_text('1')
   page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1');page.evaluate("document.documentElement.style.zoom='1'")
   results.append({'edition':edition,'status':'PASS','outputs':['power W','temperature °C prediction only','ratio % / raw'],'widths':[320,375,680,768,1024,1440],'zoom':'200% CSS','private_assets':False})
   assert not errors,errors
  finally:page.close();server.shutdown();server.server_close()
 browser.close()
(OUT/'result.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8');print('PASS generic trajectory: model-declared labels/units, multi-output switching, prediction only, percent/raw isolation, V1.2.4 readout, six widths, CSS zoom; UI fixtures')
