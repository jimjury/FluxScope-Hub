"""Real shared UI, synthetic device responses and public demo; no UART hardware."""
import json,os,subprocess,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import click_control
ROOT=Path(__file__).resolve().parents[1];ENGINE=os.environ.get('FLUX_MOBILE_REVIEW_BROWSER','chromium');OUT=ROOT/'reports/mobile-uart'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
node="const {server}=require('./tests/candidate-ui-server.cjs').createServer();server.listen(0,'127.0.0.1',()=>console.log(server.address().port));"
server=subprocess.Popen(['node','-e',node],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);port=server.stdout.readline().strip();assert port.isdigit(),port;BASE='http://127.0.0.1:'+port
result={'browser':ENGINE,'hardware_verified':False,'checks':[],'geometry':[]};errors=[];posts=[]
def save():(OUT/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
try:
 with sync_playwright() as pw:
  browser=getattr(pw,ENGINE).launch();ctx=browser.new_context(viewport={'width':375,'height':900},device_scale_factor=2,has_touch=True,accept_downloads=True);p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('request',lambda req:posts.append(req.url) if req.method=='POST' else None)
  ctx.add_init_script("window.FluxDeviceConnection={verify:async()=>({device_id:'synthetic-device',version:'1.2.33',cloud_url:''})};")
  p.goto(BASE+'/fluxscope/');p.wait_for_function('window.FluxWorkbenchReady&&!!document.getElementById("batteryTemplateApply")&&!!document.getElementById("recordingTools")',timeout=60000);click_control(p,'#experimentToolsOpen');p.locator('#toolTab-live').click();p.locator('#instrumentTemplates>summary').click();p.locator('#batteryWiring>summary').click();before=list(posts);p.locator('#batteryTemplateApply').click();expect(p.locator('#instrumentMessage')).to_contain_text('电池模板已应用');expect(p.locator('#liveRawOnly')).to_be_checked();expect(p.locator('#livePin')).to_have_value('4');expect(p.locator('#liveBaud')).to_have_value('115200');expect(p.locator('#liveFields')).to_have_value('Voltage_V,Current_A,T');assert posts==before,'Preset implicitly started device I/O'
  canonical=json.loads((ROOT/'examples/battery_uart/instrument.flux.json').read_text(encoding='utf-8'));assert p.locator('#instrumentProfile').input_value() and json.loads(p.locator('#instrumentProfile').input_value())==canonical
  with p.expect_download() as dl:p.locator('#instrumentExport').click()
  assert json.loads(dl.value.path().read_text(encoding='utf-8'))==canonical
  with p.expect_download() as dl:p.locator('#batteryWiringExport').click()
  wiring=dl.value.path().read_text(encoding='utf-8');assert '4.7 kΩ' in wiring and 'GPIO4' in wiring and 'P-' in wiring
  assert p.locator('#batteryWiring').evaluate('n=>n.scrollWidth<=n.clientWidth+1');p.screenshot(path=str(OUT/'battery-wiring-mobile.png'),full_page=True);result['checks'].append('Original visible battery preset and JSON/text exports, field/pin/unit identity, raw-only, no implicit start or requests')
  # Deterministic active recorder response, not an actual connected device.
  p.route('**/api/record/status',lambda route:route.fulfill(json={'state':'recording','active':True,'id':'synthetic-recording','name':'Test only','committed_samples':1,'committed_bytes':100,'remaining_seconds':30}))
  p.locator('#recordingTools>summary').click();p.locator('#recordingProbe').click();expect(p.locator('#recordingStop')).to_be_enabled();edited={**canonical,'source_id':'preserve-active-draft'};p.locator('#instrumentProfile').fill(json.dumps(edited));p.locator('#batteryTemplateApply').click();expect(p.locator('#instrumentMessage')).to_contain_text('请先结束');assert json.loads(p.locator('#instrumentProfile').input_value())==edited;assert posts==before;result['checks'].append('An active device record rejects preset overwrite and retains draft, without posting stop or start')
  p.locator('#experimentTools .dialog-close').click();p.wait_for_function('!document.querySelector("dialog[open]")&&!history.state?.fluxscopeNavigation?.dialogs?.length');click_control(p,'#demoRun');p.wait_for_function('S.points.length===96&&!S.active',timeout=60000);base=p.evaluate('({points:JSON.stringify(S.points),summary:JSON.stringify(S.summary)})')
  for width,height in [(320,740),(375,812),(680,900),(844,390),(1440,1000),(375,812)]:
   p.set_viewport_size({'width':width,'height':height});p.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');p.wait_for_function('mainChart._chart&&mainChart._chart.w===mainChart.clientWidth&&mainChart._chart.h===mainChart.clientHeight');mobile=p.locator('body').evaluate('n=>n.classList.contains("mobile-layout")')
   if mobile:p.get_by_role('button',name='轨迹',exact=True).click()
   p.locator('#mainChart').scroll_into_view_if_needed();p.wait_for_timeout(100)
   g=p.evaluate('''()=>{const c=document.getElementById('mainChart'),b=c.getBoundingClientRect(),v=c._chart,point=v.points[47];return {rect:b.toJSON(),bitmap:[c.width,c.height],dpr:devicePixelRatio,pointRow:point.row,x:b.x+v.xx(v.xValue(point)),y:b.y+v.h/2,rows:v.points.map(p=>p.row)}}''');result['geometry'].append({'width':width,'height':height,**g});assert abs(g['bitmap'][0]/g['rect']['width']-g['bitmap'][1]/g['rect']['height'])<.025,g
   if mobile:assert 175<=g['rect']['height']<=261 and g['rect']['width']>g['rect']['height'],g
   assert p.evaluate('()=>{const v=mainChart._chart;return v.w-v.pad.l-v.pad.r>v.h-v.pad.t-v.pad.b}'),'Actual drawing area must be wider than tall'
   p.touchscreen.tap(g['x'],g['y']);p.wait_for_function('(row)=>S.cursorRow===row',arg=g['pointRow']);assert p.evaluate('({points:JSON.stringify(S.points),summary:JSON.stringify(S.summary)})')==base;assert p.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
   if width in [375,680]:p.screenshot(path=str(OUT/f'plot-{width}x{height}.png'),full_page=True)
  result['checks'].append('Phone/landscape/desktop/DPR2 roundtrip redraws actual canvas dimensions without anisotropic bitmap scaling; tap resolves original sample; all points, scores and order unchanged')
  assert not errors,errors;result['status']='PASS';save();browser.close();print('PASS',ENGINE,result['checks'])
except Exception as e:result['status']='FAIL';result['failure']=str(e);result['errors']=errors;save();raise
finally:server.terminate();server.wait(timeout=10)
