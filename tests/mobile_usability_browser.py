"""Real DOM interaction and containment; synthetic data/APIs, never a physical phone claim."""
import ast,json,os
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import click_control
ROOT=Path(os.environ.get('FLUXSCOPE_TEST_ROOT',Path(__file__).resolve().parents[1]))
OUT=ROOT/'reports/v129-usability';OUT.mkdir(parents=True,exist_ok=True)
tree=ast.parse((ROOT/'tests/generic_trajectory_browser.py').read_text(encoding='utf-8'))
FIXTURE=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FIXTURE' for t in n.targets))
class Handler(SimpleHTTPRequestHandler):
 def do_GET(self):
  if self.path.startswith('/api/'):
   v={'token':'fixture','catalog':{'models':[],'weights':[],'datasets':[]},'version':'test','root':'local','envs':[],'settings':{}} if self.path.startswith('/api/bootstrap') else {}
   self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(v).encode())
  else:super().do_GET()
 def log_message(self,*a):pass
def geometry(page,where):
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),where
 bad=page.locator('.card:visible,dialog:visible').evaluate_all('es=>es.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.id||e.className)')
 assert not bad,(where,bad)
def controls(page,where):
 page.wait_for_timeout(120)
 bad=page.locator('button:visible,select:visible,input:visible,summary:visible').evaluate_all('es=>es.filter(e=>!e.matches("[type=checkbox],[type=radio]")).filter(e=>e.getBoundingClientRect().height<44).map(e=>({id:e.id,text:e.outerHTML.slice(0,200),h:e.getBoundingClientRect().height}))')
 assert not bad,(where,'touch height',bad)
 bad=page.locator('select:visible,input:visible').evaluate_all('es=>es.filter(e=>!e.matches("[type=checkbox],[type=radio]")).filter(e=>parseFloat(getComputedStyle(e).fontSize)<16).map(e=>e.id)')
 assert not bad,(where,'input text',bad)
def card(page,where):
 assert page.locator('.readout-card').bounding_box()['height']<=max(600,page.viewport_size['height']*.8),(where,'unbounded readout height')
 assert page.locator('.readout-card').evaluate('e=>{const r=e.getBoundingClientRect();return [...e.querySelectorAll(".readout-stats>div,.crystal,.display-control:not(.hidden),.residual-chart:not([hidden])")].filter(n=>n.getClientRects().length&&getComputedStyle(n).display!=="none").every(n=>{const b=n.getBoundingClientRect();return b.left>=r.left-1&&b.right<=r.right+1&&b.top>=r.top-1&&b.bottom<=r.bottom-8})}'),(where,'readout children outside card')
results=[];inventory=[]
with sync_playwright() as pw:
 browser=pw.chromium.launch()
 for ed in ('site','web'):
  server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime'/ed)));Thread(target=server.serve_forever,daemon=True).start()
  page=browser.new_page(viewport={'width':1440,'height':900},has_touch=True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  try:
   page.goto('http://127.0.0.1:'+str(server.server_port)+'/')
   # bind() creates overviewZoom before asynchronous catalog/IndexedDB bootstrap
   # completes. Injecting then lets late initialization erase the test run.
   page.wait_for_function('window.FluxWorkbenchReady===true && typeof S!=="undefined" && !!S.overviewZoom')
   page.evaluate(FIXTURE);page.evaluate("document.getElementById('chartEmpty').classList.add('hidden')")
   for w,h in [(1024,640),(1440,640),(1440,900),(1024,900)]:
    page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(180);geometry(page,(ed,w,h));card(page,(ed,w,h))
    # The requested design moves the point-error plot into Run details and places
    # transport below the main plot. Verify those real entries and containment.
    click_control(page,'#previewRunDetailsOpen');expect(page.locator('#previewRunDetails .residual-chart')).to_be_visible();page.locator('#previewRunDetails .dialog-close').click()
    expect(page.locator('#pointLatency')).to_be_visible();assert page.locator('#featureCharts canvas').evaluate_all('es=>es.length>0&&es.every(e=>e.getBoundingClientRect().height>=30)'),(ed,w,h,'input curves collapsed')
    assert page.evaluate('()=>{const plot=document.querySelector(".chart-card").getBoundingClientRect(),bar=document.getElementById("transport").getBoundingClientRect(),input=document.querySelector(".inputs-card").getBoundingClientRect();return bar.top>=plot.top&&bar.bottom<=plot.bottom+1&&input.top>=plot.bottom-1&&document.getElementById("mainChart").getBoundingClientRect().height>=180}'),(ed,w,h,'plot/control/input containment')
    if w==1440 and h==900:assert page.locator('.inputs-card').bounding_box()['y']+page.locator('.inputs-card').bounding_box()['height']<=h+1,(ed,w,h,'desktop same-screen')
    page.locator('.readout-card').screenshot(path=str(OUT/f'{ed}-{w}-{h}-readout.png'))
    page.screenshot(path=str(OUT/f'{ed}-{w}-{h}-overview.png'),animations='disabled')
   if ed=='site':
    for w,h in [(320,740),(375,812),(680,900),(768,1024),(812,375)]:
     page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(160)
     for tab in ('studio','assets','history','guide'):
      # Landscape puts page navigation in More; portrait keeps it in the header.
      if not page.locator('[data-tab='+tab+']').is_visible():page.get_by_role('button',name='更多',exact=True).click()
      page.locator('[data-tab='+tab+']').click();geometry(page,(w,h,tab));controls(page,(w,h,tab))
      if tab=='guide':
       text=page.locator('#guidePage').inner_text();assert not any(x in text for x in ['Python','START.cmd','pip install','源码快照']);assert page.locator('#guidePage .guide-number').count()==0;assert page.locator('#guidePage p').evaluate_all('es=>es.every(e=>parseFloat(getComputedStyle(e).fontSize)>=14)')
      assert 'Python' not in page.locator('#memoryCaption').text_content()
      inventory.extend(page.locator('button:visible,select:visible,input:visible,summary:visible,a:visible').evaluate_all('es=>es.map(e=>({page:document.body.dataset.page,id:e.id,tag:e.tagName,text:(e.textContent||e.getAttribute("aria-label")||"").trim().slice(0,100)}))'))
      if w==375:page.screenshot(path=str(OUT/f'mobile-{tab}.png'),full_page=True,animations="disabled")
     if not page.locator('[data-tab=studio]').is_visible():page.get_by_role('button',name='更多',exact=True).click()
     page.locator('[data-tab=studio]').click()
     for name in ('轨迹','指标','输入'):
      page.get_by_role('button',name=name,exact=True).click();geometry(page,(w,name));controls(page,(w,name))
     page.get_by_role('button',name='轨迹',exact=True).click();card(page,(w,h,'mobile'))
     for name,dialog in [('参数','参数与连接'),('更多','更多操作'),('图表工具','图表工具')]:
      page.get_by_role('button',name=name,exact=True).click();d=page.get_by_role('dialog',name=dialog,exact=True);expect(d).to_be_visible();geometry(page,(w,dialog));controls(page,(w,dialog))
      if name=='更多':
       sizes=d.locator('.top-actions button:visible').evaluate_all('es=>es.map(e=>getComputedStyle(e).fontSize)');assert len(set(sizes))==1,sizes
       assert '下载电脑版' not in d.inner_text() and '下载本地版' not in d.inner_text()
       page.locator('#themeToggle').click();expect(d).to_be_visible();page.locator('#themeToggle').click()
      if w==375:page.screenshot(path=str(OUT/f'mobile-{name}.png'),full_page=True,animations="disabled")
      d.get_by_role('button',name='关闭',exact=True).click();expect(d).not_to_be_visible()
     if w==375:
      page.get_by_role('button',name='参数',exact=True).click();page.get_by_role('group',name='参数分组').get_by_role('button',name='设置',exact=True).click();page.locator('#openAdvanced').click()
      expect(page.locator('#advancedDialog')).to_be_visible();geometry(page,'advanced');controls(page,'advanced')
      assert page.locator('#pythonPath').count()==0 and page.locator('#envSelect').count()==0
      page.locator('#closeAdvanced').click();page.get_by_role('dialog',name='参数与连接',exact=True).get_by_role('button',name='关闭',exact=True).click()
      page.get_by_role('button',name='更多',exact=True).click();page.locator('#openResults').click();expect(page.locator('#resultsDialog')).to_be_visible();geometry(page,'results');controls(page,'results');page.locator('#closeResults').click()
      page.locator('#openOtherTargets').click();expect(page.locator('#otherTargetsDialog')).to_be_visible();geometry(page,'other targets');controls(page,'other targets');page.locator('#closeOtherTargets').click()
      page.get_by_role('button',name='输入',exact=True).click();page.locator('.signal-detail:visible').first.click();expect(page.locator('#signalDialog')).to_be_visible();geometry(page,'signal detail');controls(page,'signal detail');page.locator('#closeSignalDialog').click()
      page.get_by_role('button',name='轨迹',exact=True).click()
     assert page.evaluate('S.points.length')==30
    page.set_viewport_size({'width':1440,'height':900});page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_timeout(160);geometry(page,'200%');page.evaluate("document.documentElement.style.zoom='1'")
   assert not errors,errors;results.append({'edition':ed,'status':'PASS','physical_device':False})
  finally:page.close();server.shutdown();server.server_close()
 browser.close()
(OUT/'result.json').write_text(json.dumps({'results':results,'control_inventory':inventory},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS mobile page/menu/control inventory, consistent menu fonts, 44px targets, 16px fields, all readout children contained across desktop and mobile sizes; synthetic UI data')
