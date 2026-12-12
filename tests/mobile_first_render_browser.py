"""Hold application JS to inspect the real first frame, then finish loading the actual UI."""
from pathlib import Path
from urllib.parse import urlsplit
import json,time
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/android-mobile';OUT.mkdir(parents=True,exist_ok=True)
rows=[];mode={'fail':False}
with sync_playwright() as pw:
 browser=pw.chromium.launch()
 for width in (375,1440):
  page=browser.new_page(viewport={'width':width,'height':900});errors=[];pending=[]
  page.clock.install()
  page.on('pageerror',lambda e:errors.append(str(e)))
  def route(r):
   path=urlsplit(r.request.url).path
   if path=='/api/session/heartbeat':return r.fulfill(json={})
   if not path.startswith('/fluxscope/'):return r.fulfill(status=404,body='Unknown')
   name=path[len('/fluxscope/'):] or 'index.html'
   if name=='app.js':
    if mode['fail']:return r.fulfill(status=503,body='Synthetic unavailable script')
    pending.append(r);return
   f=ROOT/'runtime/site'/name
   if not f.is_file():return r.fulfill(status=404,body='Unknown')
   return r.fulfill(body=f.read_bytes(),content_type={'.js':'text/javascript','.css':'text/css','.html':'text/html','.json':'application/json','.svg':'image/svg+xml'}.get(f.suffix,'text/plain'))
  page.route('**/*',route);start=time.monotonic();page.goto('http://device.test/fluxscope/',wait_until='commit')
  expect(page.locator('#workbenchLoading')).to_be_visible()
  page.wait_for_function("document.querySelector('script[src*=\"app.js\"]')!==null")
  page.wait_for_timeout(200)
  assert pending
  if width==375:
   page.clock.fast_forward(16000)
   expect(page.locator('#workbenchLoading')).to_contain_text('加载时间较长')
  assert page.locator('#workbenchLoading').evaluate('e=>{let r=e.getBoundingClientRect();return r.left===0&&r.top===0&&r.width>=innerWidth&&r.height>=innerHeight}')
  page.screenshot(path=str(OUT/('first-load-'+str(width)+'.png')))
  pending.pop().fulfill(body=(ROOT/'runtime/site/app.js').read_bytes(),content_type='text/javascript')
  expect(page.locator('#workbenchLoading')).to_have_count(0)
  page.wait_for_function("typeof S!=='undefined'&&!!S.catalog&&!!$('demoRaw').onclick")
  assert page.locator('body').get_attribute('aria-busy') is None
  assert page.locator('#readoutTitle').inner_text()=='当前预测'
  assert '不必上传文件。' not in page.locator('#demoCard').inner_text()
  if width==375:assert page.locator('body').evaluate('e=>e.classList.contains("mobile-layout")')
  assert not errors,errors
  page.screenshot(path=str(OUT/('ready-'+str(width)+'.png')))
  rows.append({'width':width,'held_app_ms':200,'loading_and_ready':'PASS','seconds_to_ready_with_fixture':round(time.monotonic()-start,3)})
  page.close()
 mode['fail']=True
 page=browser.new_page(viewport={'width':375,'height':812});page.route('**/*',route)
 page.clock.install()
 page.goto('http://device.test/fluxscope/',wait_until='domcontentloaded')
 expect(page.locator('#workbenchLoading')).to_contain_text('加载失败')
 page.clock.fast_forward(16000)
 expect(page.locator('#workbenchLoading')).to_contain_text('加载失败')
 page.screenshot(path=str(OUT/'first-load-failure.png'))
 rows.append({'width':375,'synthetic_script_503':'explicit failure, never false ready'})
 page.close();browser.close()
(OUT/'first-render-v127.json').write_text(json.dumps({'status':'PASS','scope':'Actual bundled DOM and JS with artificial delayed JS; not measured ESP32 Wi-Fi throughput','cases':rows},indent=2))
print('PASS first-frame loading coverage and complete mobile/desktop initialization under delayed app JS')
