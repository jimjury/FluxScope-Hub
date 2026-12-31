"""Shared mobile dialog geometry under legacy CSSOM representations; no OEM-device claim."""
import json,os,sys
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'));import soh_workspace_browser as host
from ui_navigation_support import click_control
ENGINE=os.environ.get('FLUX_TEST_ENGINE') or os.environ.get('FLUX_BROWSER','chromium');OUT=ROOT/'reports/mobile-dialog-compat'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
server=ThreadingHTTPServer(('127.0.0.1',0),host.Handler);Thread(target=server.serve_forever,daemon=True).start();rows=[];errors=[]
def close(page,dialog):
 dialog.locator('.dialog-close').first.click();page.wait_for_function('!document.querySelector("dialog[open]")&&!history.state?.fluxscopeNavigation?.dialogs?.length')
def fitted(page,dialog,scale):
 expect(dialog).to_be_visible();width=page.viewport_size['width'];height=page.viewport_size['height']
 page.wait_for_function('''({id,height,scale})=>Math.abs(document.getElementById(id).getBoundingClientRect().height-(height-24*scale))<3''',arg={'id':dialog.get_attribute('id'),'height':height,'scale':scale})
 box=dialog.bounding_box();assert abs(box['width']-(width-24*scale))<3 and abs(box['height']-(height-24*scale))<3,box
 assert box['x']>=0 and box['y']>=0 and box['x']+box['width']<=width+1 and box['y']+box['height']<=height+1,box
 assert dialog.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
 return box
try:
 with sync_playwright() as pw:
  b=getattr(pw,ENGINE).launch()
  for representation in ('native','percentage','unreliable-number'):
   c=b.new_context(viewport={'width':390,'height':844},device_scale_factor=3,has_touch=True)
   c.add_init_script('window.zoomRepresentation='+json.dumps(representation))
   c.add_init_script('''(()=>{const native=getComputedStyle;window.getComputedStyle=function(e,p){const s=native(e,p);if(e!==document.documentElement||p||zoomRepresentation==='native')return s;return new Proxy(s,{get(t,k){if(k==='zoom'){if(zoomRepresentation==='unreliable-number')return '3';const v=t.zoom,n=parseFloat(v);return Number.isFinite(n)?String(n*100)+'%':v}const v=Reflect.get(t,k,t);return typeof v==='function'?v.bind(t):v}})}})()''')
   p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/');p.wait_for_function('!!document.body.dataset.workbenchLayout')
   for scale in ((1,) if representation=='unreliable-number' else (1,1.5,2)):
    p.evaluate('(z)=>document.documentElement.style.zoom=String(z)',scale)
    for label,title in [('参数','参数与连接'),('更多','更多操作')]:
     p.get_by_role('button',name=label,exact=True).click();d=p.get_by_role('dialog',name=title,exact=True);box=fitted(p,d,scale)
     if representation=='native' and scale==1:p.screenshot(path=str(OUT/('parameters.png' if label=='参数' else 'more.png')))
     close(p,d);rows.append({'representation':representation,'scale':scale,'dialog':label,'box':box})
    click_control(p,'#sdOpen');d=p.locator('#sdDialog');fitted(p,d,scale);close(p,d)
   p.evaluate('document.documentElement.style.zoom=""');p.set_viewport_size({'width':1440,'height':1000});p.wait_for_function('!document.body.classList.contains("mobile-layout")');assert not p.locator('#sdDialog').evaluate('e=>e.style.position||e.style.width||e.style.height')
   c.close()
  b.close()
 assert not errors,errors
 (OUT/'result.json').write_text(json.dumps({'status':'PASS','engine':ENGINE,'physical_android':False,'cases':rows,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');print('PASS',ENGINE,'native/percentage/inconsistent CSSOM; natural panels; real root zoom1/1.5/2; SD and desktop restore')
finally:server.shutdown();server.server_close()
