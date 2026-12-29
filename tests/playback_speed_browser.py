"""Real four-choice controls and page-open defaults; browser engine, not Android OS."""
import json,os,sys
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host
ENGINE=os.environ.get('FLUX_TEST_ENGINE','chromium');errors=[];checks=[]
server=ThreadingHTTPServer(('127.0.0.1',0),host.Handler);Thread(target=server.serve_forever,daemon=True).start()
try:
 with sync_playwright() as pw:
  browser=getattr(pw,ENGINE).launch()
  for profile in ('soc','soh'):
   for width in (390,1440):
    page=browser.new_page(viewport={'width':width,'height':844});page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/?profile={profile}')
    page.wait_for_function("!!document.body.dataset.workbenchLayout&&window.FluxWorkbenchReady&&(window.FLUX_TASK_PROFILE?.id!=='soh'||window.sohProfile?.state.workspaceReady)")
    select=page.locator('#mobileSpeed')
    assert select.locator('option').all_text_contents()==['0.5×','1×','2×','最大']
    expect(select).to_have_value('1');assert page.evaluate('speed()')=='1'
    for index,value in [('0','0.5'),('1','1'),('2','max70'),('3','max')]:
     select.select_option(index);assert page.evaluate('speed()')==value;expect(page.locator('#speedLabel')).to_have_text({'0':'0.5×','1':'1×','2':'2×','3':'最大'}[index])
    page.evaluate('saveWorkspace()');page.reload()
    page.wait_for_function("window.FluxWorkbenchReady&&(window.FLUX_TASK_PROFILE?.id!=='soh'||window.sohProfile?.state.workspaceReady)")
    expect(page.locator('#mobileSpeed')).to_have_value('1');assert page.evaluate('speed()')=='1'
    assert page.evaluate("['0.1','2','5','20'].map(normalizedPlaybackSpeed)")==['0.5','max70','max','max']
    if profile=='soh':
     # Exercise actual CNN at the new fractional mode; independent fixture is 80%.
     page.locator('#mobileSpeed').select_option('2');page.locator('#startBtn').click()
     page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9')
     assert all(abs(p['prediction']-80)<1e-4 for p in page.evaluate('sohProfile.state.received'))
     assert page.evaluate("api('/api/run?id='+S.run).then(r=>r.request.speed)")=='max70'
    checks.append({'profile':profile,'width':width,'status':'PASS'});page.close()
  browser.close()
 assert not errors,errors
 out=ROOT/'reports/playback-speed'/ENGINE;out.mkdir(parents=True,exist_ok=True);(out/'result.json').write_text(json.dumps({'engine':ENGINE,'physical_android':False,'checks':checks},ensure_ascii=False,indent=2),encoding='utf-8')
 print('PASS',ENGINE,'SOC/SOH desktop/phone four choices, new-open 1x, legacy mapping, real CNN max70')
finally:server.shutdown();server.server_close()
