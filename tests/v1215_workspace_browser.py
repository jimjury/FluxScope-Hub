"""Accepted toolbar/mobile layout on actual engines and public demo inference.

No physical ESP32, SD card or phone is simulated as real hardware.
FLUX_SITE_DIR also permits validation of the staged firmware web image.
"""
import json,os
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
ENGINE=os.environ.get('FLUX_BROWSER','chromium')
OUT=ROOT/'reports/v1215'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=os.environ.get('FLUX_SITE_DIR',str(ROOT/'runtime/site'))))
Thread(target=server.serve_forever,daemon=True).start()
results=[];errors=[]
try:
 with sync_playwright() as pw:
  options={}
  if os.environ.get('FLUX_BROWSER_CHANNEL'):options['channel']=os.environ['FLUX_BROWSER_CHANNEL']
  browser=getattr(pw,ENGINE).launch(**options)
  page=browser.new_page(viewport={'width':1440,'height':900},has_touch=True)
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(f'http://127.0.0.1:{server.server_port}/#tab=studio')
  page.wait_for_function("typeof S!=='undefined'&&!!S.overviewZoom&&!document.getElementById('workbenchLoading')")
  expect(page.locator('#demoHeading,#inputSignalNote,#studioPage>#demoCard')).to_have_count(0)
  expect(page.locator('#truthValue')).to_have_text('—')
  for width in (1910,1440,1024,768,680,430,393,375,320):
   page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(160)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
   if width>950:
    # Approved regrouping: raw/demo remain complete actions in More; results
    # stays directly accessible beside Experiment tools. The four speeds use
    # the same original handler through a select on desktop and phone.
    reveal_control(page,'#demoRaw')
    positions=page.evaluate("['demoRaw','demoRun'].map(id=>{const e=$(id),r=e.getBoundingClientRect();return {id,top:r.top,bottom:r.bottom,menu:!!e.closest('.preview-actions-menu')}})")
    assert all(p['menu'] for p in positions),positions
    assert positions[1]['top']>=positions[0]['bottom'],positions
    assert page.locator('#openResults').evaluate('e=>!!e.closest(".preview-heading-actions")')
    page.locator('.preview-actions-menu>summary').click()
    assert page.locator('#mobileSpeed').is_visible()
    assert page.locator('#mobileSpeed option').count()==4
   else:
    page.get_by_role('button',name='更多',exact=True).click()
    dialog=page.get_by_role('dialog',name='更多操作',exact=True)
    for control in ('demoRaw','demoRun','openResults'):
     expect(dialog.locator('#'+control)).to_be_visible()
     assert dialog.locator('#'+control).evaluate('e=>e.getBoundingClientRect().height>=44')
    assert dialog.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    dialog.get_by_role('button',name='关闭',exact=True).click()
  # Exercise the mobile menu, not just desktop actions resized to a phone.
  page.get_by_role('button',name='更多',exact=True).click();click_control(page,'#demoRaw')
  expect(page.get_by_role('dialog',name='更多操作',exact=True)).not_to_be_visible()
  expect(page.locator('#rawPage')).to_be_visible();page.wait_for_function('!S.demoLoading')
  page.get_by_role('button',name='更多',exact=True).click();page.locator('#exitDemo').click()
  page.wait_for_function('!S.demoBack');expect(page.locator('#studioPage')).to_be_visible()
  page.locator('#mobileSpeed').select_option('3');page.get_by_role('button',name='更多',exact=True).click();click_control(page,'#demoRun')
  page.wait_for_function("S.summary?.status==='completed'&&!S.active&&!S.demoLoading",timeout=30000)
  expect(page.get_by_role('dialog',name='更多操作',exact=True)).not_to_be_visible()
  assert page.evaluate('S.points.length===96')
  page.get_by_role('button',name='更多',exact=True).click();page.locator('#exitDemo').click()
  page.wait_for_function('!S.demoBack');expect(page.locator('#pointCounter')).to_have_text('0')
  page.set_viewport_size({'width':1440,'height':900})
  click_control(page,'#demoRaw');expect(page.locator('#rawPage')).to_be_visible()
  click_control(page,'#demoRun')
  page.wait_for_function("S.summary?.status==='completed'&&!S.active&&!S.demoLoading",timeout=30000)
  assert page.evaluate('S.points.length===96&&S.points.every(p=>Number.isFinite(p.prediction))')
  assert page.evaluate("$('truthValue').textContent===formatTargetValue(resultFor(S.points.at(-1),focusSpec()).truth,focusSpec())")
  for value in (None,0):
   page.evaluate('(v)=>renderFocusReadout({prediction:1,truth:v,error:null})',value)
   expect(page.locator('#truthValue')).to_have_text('—' if value is None else page.evaluate('formatTargetValue(0,focusSpec())'))
   expect(page.locator('#errorValue')).to_have_text('—')
  page.evaluate('updateReadout()')
  page.screenshot(path=str(OUT/'desktop.png'))
  for width,height in ((393,852),(375,812),(430,932),(320,740),(680,900),(768,1024),(852,393)):
   page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(180)
   box=page.evaluate("""()=>{
    const bar=$('transport').getBoundingClientRect(),glass=document.querySelector('.crystal').getBoundingClientRect(),v=$('lcdValue').getBoundingClientRect();
    const controls=[...$('transport').querySelectorAll('button,select,.transport-state,.transport-progress')].filter(e=>e.getClientRects().length);
    const invalid=controls.filter(e=>{const r=e.getBoundingClientRect();return r.left<bar.left-1||r.right>bar.right+1||r.top<bar.top-1||r.bottom>bar.bottom+1}).map(e=>e.id||e.className);
    return {height:bar.height,centerX:Math.abs((v.left+v.right-glass.left-glass.right)/2),centerY:Math.abs((v.top+v.bottom-glass.top-glass.bottom)/2),invalid,overflow:document.documentElement.scrollWidth>innerWidth+1};
   }""")
   assert box['height']<=(64 if width>=680 else 114),(width,height,box)
   assert box['centerX']<=2 and box['centerY']<=2,(width,height,box)
   assert not box['invalid'] and not box['overflow'],(width,height,box)
   for control in ('startBtn','stopBtn','pauseBtn','mobileSpeed'):
    if page.locator('#'+control).is_visible():assert page.locator('#'+control).evaluate('e=>e.getBoundingClientRect().height>=48'),control
   assert page.locator('#startBtn:visible,#pauseBtn:visible').count()==1
   select=page.locator('#mobileSpeed')
   assert select.evaluate('e=>parseFloat(getComputedStyle(e).fontSize)>=16')
   assert select.bounding_box()['width']<=80
   select.focus()
   assert select.evaluate('e=>parseFloat(getComputedStyle(e).outlineOffset)<=-parseFloat(getComputedStyle(e).outlineWidth)')
   assert select.evaluate("e=>{const a=e.getBoundingClientRect(),b=$('startBtn').getBoundingClientRect();return a.bottom<=b.top||a.right<=b.left||a.left>=b.right}")
   results.append({'width':width,'viewport_height':height,**box})
   if width in (393,320,852):page.screenshot(path=str(OUT/f'mobile-{width}.png'))
  page.set_viewport_size({'width':393,'height':852})
  expect(page.locator('#mobileSpeed')).to_have_value('3')
  page.locator('#mobileSpeed').select_option('0');expect(page.locator('#speedRange')).to_have_value('0')
  page.locator('#startBtn').click();page.wait_for_function('S.active&&S.points.length>0',timeout=15000)
  page.locator('#pauseBtn').click();page.wait_for_function('S.paused')
  page.locator('#mobileSpeed').select_option('1');expect(page.locator('#speedLabel')).to_have_text('1×')
  page.locator('#pauseBtn').click();page.wait_for_function('!S.paused')
  page.locator('#stopBtn').click();expect(page.locator('#endRunDialog')).to_be_visible()
  page.get_by_role('button',name='确认结束',exact=True).click();page.wait_for_function('!S.active',timeout=15000)
  page.set_viewport_size({'width':1440,'height':900});page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_timeout(180)
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  assert not errors,errors
  browser.close()
finally:server.shutdown();server.server_close()
(OUT/'result.json').write_text(json.dumps({'status':'PASS','engine':ENGINE,'geometry':results,'public_demo_points':96,'playback_controls':'PASS','errors':errors,'physical_device':False},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS V1.2.15 toolbar, truth placeholders, compact mobile transport, centered numbers, focus spacing and actual 96-point demo:',ENGINE)
