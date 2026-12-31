"""Presentation and layout on real browser engines; explicit synthetic UI points."""
import ast,json,os
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
ENGINE=os.environ.get('FLUX_BROWSER','chromium')
OUT=ROOT/'reports/v1214'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
tree=ast.parse((ROOT/'tests/generic_trajectory_browser.py').read_text(encoding='utf-8'))
FIXTURE=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FIXTURE' for t in n.targets))
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass

server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime/site')))
Thread(target=server.serve_forever,daemon=True).start()
try:
 with sync_playwright() as pw:
  browser=getattr(pw,ENGINE).launch();page=browser.new_page(viewport={'width':1440,'height':900},has_touch=True)
  errors=[];page.on('pageerror',lambda e:errors.append(e.stack or str(e)))
  page.goto(f'http://127.0.0.1:{server.server_port}/');page.wait_for_function("typeof S!=='undefined'&&!!S.overviewZoom&&!!S.token&&!document.documentElement.classList.contains('workbench-loading')")
  page.evaluate(FIXTURE);page.evaluate("$('chartEmpty').classList.add('hidden')")
  expect(page.locator('#targetDisplay')).to_have_value('raw')
  assert page.locator('#targetDisplay option').count()==1,'Equivalent model-unit and raw views must not duplicate'
  page.evaluate("""() => {
   S.runOutputs.push({id:'SOC',label:'状态量',unit:'%',factor:100},{id:'ratio',label:'比例量',unit:'',factor:1});
   S.points.forEach(p=>{p.outputs.SOC={prediction:74.5,truth:73.5,error:1,is_scored:true};p.outputs.ratio={prediction:.5};});
   S.summary.target_metrics={power:{RMSE:1,MAE:1,scored:28},SOC:{RMSE:1,MAE:1,scored:28}};
   S.runTargets.SOC={column:'SOC',factor:100};renderTargets(S.runOutputs);
  }""")
  page.select_option('#targetFocus','SOC');expect(page.locator('#targetDisplay')).to_have_value('raw')
  expect(page.locator('#lcdValue')).to_have_text('0.745');expect(page.locator('#lcdUnit')).to_have_text('')
  assert page.locator('#targetDisplay option').all_text_contents()==['原始数值','百分比']
  original=page.evaluate('JSON.stringify([S.points,S.summary])')
  page.select_option('#targetDisplay','declared');expect(page.locator('#lcdValue')).to_have_text('74.5')
  expect(page.locator('#lcdUnit')).to_have_text('%');expect(page.locator('#rmseValue')).to_have_text('1')
  page.select_option('#targetDisplay','raw');expect(page.locator('#rmseValue')).to_have_text('0.01')
  page.select_option('#targetFocus','ratio')
  assert page.locator('#targetDisplay option').count()==3
  page.select_option('#targetDisplay','ratioPercent');expect(page.locator('#lcdValue')).to_have_text('50')
  page.select_option('#targetDisplay','asPercent');expect(page.locator('#lcdValue')).to_have_text('0.5')
  assert page.evaluate('JSON.stringify([S.points,S.summary])')==original,'Formatting changed stored results or scores'
  page.select_option('#targetFocus','SOC');expect(page.locator('#targetDisplay')).to_have_value('raw')
  page.evaluate("""() => {
   const p=S.points.at(-1);p.row=Number.MAX_SAFE_INTEGER-1;p.time=1e15;p.inference_ms=1.234567e100;
   S.total=Number.MAX_SAFE_INTEGER;S.latencyTotal=1.234567e100;S.min=1e-12;S.max=p.inference_ms;S.peak=1e12;S.started=-1e15;
   updateReadout();
  }""")
  expect(page.locator('#pointLatency')).to_contain_text('e100');assert page.locator('#pointLatency').get_attribute('title')=='1.234567e+100 ms'
  assert page.locator('#pointLatency').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')>=14
  assert page.locator('#pointLatency small').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')>=12
  widths=[(320,740),(375,812),(680,900),(768,1024),(812,375),(1024,640),(1440,640),(1440,900),(1920,1080)]
  for width,height in widths:
   page.set_viewport_size({'width':width,'height':height})
   page.evaluate('async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}');page.wait_for_timeout(120)
   try:
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),'document overflow'
    assert page.locator('.readout-card').evaluate('e=>e.scrollWidth<=e.clientWidth+1'),'readout overflow'
    assert page.locator('.readout-card').evaluate("""e=>{const r=e.getBoundingClientRect();return [...e.querySelectorAll('.crystal,.display-control,.readout-stats>div,.residual-chart')].filter(n=>n.getClientRects().length&&getComputedStyle(n).display!=='none').every(n=>{const b=n.getBoundingClientRect();return b.left>=r.left-1&&b.right<=r.right+1&&b.top>=r.top&&b.bottom<=r.bottom-8})}"""),'readout child outside card'
    assert page.locator('#lcdValue').evaluate("e=>{const a=e.getBoundingClientRect(),b=e.closest('.crystal').getBoundingClientRect();return a.top>=b.top&&a.bottom<=b.bottom}"),'prediction clipped'
    assert page.locator('#pointLatency').evaluate('e=>e.scrollWidth<=e.clientWidth+1'),'point latency overflow'
    if width>950:
     for links in page.locator('.topbar .device-nav-links').all():expect(links).not_to_be_visible()
     expect(reveal_control(page,'.config-panel a[href="/resources.html"]')).to_be_visible()
     assert page.evaluate("(()=>{const plot=document.querySelector('.chart-card').getBoundingClientRect(),bar=$('transport').getBoundingClientRect(),inputs=document.querySelector('.inputs-card').getBoundingClientRect();return bar.top>=plot.top&&bar.bottom<=plot.bottom+1&&inputs.top>=plot.bottom-1&&document.querySelector('.metric-grid').closest('.readout-card')!==null})()"),'plot/input/readout controls overlap'
     assert page.locator('#pointLatency').evaluate('e=>e.parentElement.getBoundingClientRect().width')>=page.locator('.readout-stats').bounding_box()['width']*.9
    if width==1440 and height==900:assert page.locator('.crystal').bounding_box()['height']<=132,'oversized prediction panel'
    if width in (375,1440):page.screenshot(path=str(OUT/f'readout-{width}-{height}.png'),full_page=True)
   except BaseException:
    page.screenshot(path=str(OUT/f'failure-{width}-{height}.png'),full_page=True)
    print(width,height,page.locator('.readout-card').evaluate("e=>({card:e.getBoundingClientRect().toJSON(),items:[...e.querySelectorAll('.crystal,.lcd-value,.readout-stats,.residual-chart')].map(x=>({class:x.className,box:x.getBoundingClientRect().toJSON()}))})"),flush=True)
    raise
  page.set_viewport_size({'width':1440,'height':900});page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_timeout(150)
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.evaluate("document.documentElement.style.zoom='1';document.documentElement.dataset.theme='dark'")
  page.screenshot(path=str(OUT/'dark-readout.png'),full_page=True)
  assert not errors,errors;browser.close()
finally:server.shutdown();server.server_close()
(OUT/'result.json').write_text(json.dumps({'status':'PASS','engine':ENGINE,'widths':widths,'raw_default':True,'equivalent_choices_removed':True,'long_values_and_units_readable':True,'stored_scores_unchanged':True,'physical_device':False},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS V1.2.14 raw defaults, unique conversions, unchanged scores and bounded long-value readout:',ENGINE)
