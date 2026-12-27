"""Mobile-first browser acceptance with explicit UART HTTP simulation; no physical phone claim."""
import os,json,sys
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'));import workflow_browser as host

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),host.Handler);Thread(target=server.serve_forever,daemon=True).start();errors=[];checks=[];out=ROOT/'reports/mobile-workflow';out.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as pw:
            engine=os.environ.get('FLUX_TEST_ENGINE','chromium');browser=getattr(pw,engine).launch();device=pw.devices['iPhone 13'] if engine=='webkit' else {'viewport':{'width':390,'height':844},'has_touch':True} if engine=='firefox' else pw.devices['Pixel 7'];context=browser.new_context(**device,accept_downloads=True);page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh');page.wait_for_function('window.sohProfile?.state.task&&document.getElementById("liveStart")')
            def tools():page.locator('.mobile-head-actions button',has_text='更多').click();page.locator('#experimentToolsOpen').click()
            tools();page.locator('#toolTab-live').click();page.select_option('#livePin','4');page.locator('#liveStart').click();page.wait_for_function('S.live&&S.points.length===12');page.locator('#closeExperimentTools').click();page.locator('#stopBtn').click();expect(page.locator('#endRunDialog')).to_be_visible();page.locator('#endRunDialog button[value=cancel]').click();assert page.evaluate('S.live&&S.active');page.locator('#stopBtn').click();page.locator('#endRunDialog button[value=end]').click();page.wait_for_function('!S.active&&S.liveRecord?.points.length===12');assert page.evaluate('S.liveRecord.summary.scored===0&&S.liveRecord.summary.RMSE===null');checks.append('mobile first entry through More menu; actual live worker; original stop dialog cancellation and confirmed save')
            tools();page.locator('#toolTab-live').click();page.locator('#liveRawOnly').check();page.locator('#liveFields').fill('pressure,speed,force,ambient');page.locator('#liveStart').click();page.wait_for_function('S.live&&S.points.length===12');page.locator('#closeExperimentTools').click();page.wait_for_function('document.body.classList.contains("capture-only")');assert page.locator('.readout-card').is_visible()==False
            assert page.evaluate('S.signalView.features.map(f=>f.name)')==['pressure','speed','force','ambient'];seen=[]
            while True:
                seen+=page.locator('#featureCharts .feature-chart header>span').all_text_contents()
                if not page.locator('#signalNext').is_visible() or page.locator('#signalNext').is_disabled():break
                page.locator('#signalNext').click()
            assert set(seen)=={'pressure','speed','force','ambient'},(seen,page.evaluate('({page:S.signalView.page,pageSize:S.signalView.pageSize,visible:S.signalView.visible,navHidden:document.getElementById("signalPageNav").className,controls:document.getElementById("signalControls").className})'))
            page.locator('#stopBtn').click();page.locator('#endRunDialog button[value=end]').click();page.wait_for_function('!S.active&&S.liveRecord?.request.capture_only');assert page.evaluate('S.liveRecord.points.every(p=>p.prediction===null&&p.truth===null)');checks.append('generic four-field capture uses original signal charts and no invented inference metrics')
            tools();page.locator('#toolTab-live').click()
            for width,height in [(320,780),(375,812),(390,844),(844,390),(390,844)]:
                page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(120);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,height)
                for selector in ['#experimentTools','#workflowLivePanel']:assert page.locator(selector).evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(width,height,selector)
                active=page.locator('#toolTab-live');expect(active).to_have_attribute('aria-selected','true');geometry=active.evaluate('e=>{const a=e.getBoundingClientRect(),b=e.parentElement.getBoundingClientRect();return {left:a.left,right:a.right,containerLeft:b.left,containerRight:b.right,scroll:e.parentElement.scrollLeft}}');assert geometry['left']>=geometry['containerLeft']-2 and geometry['right']<=geometry['containerRight']+2,(width,height,geometry)
                for selector in ['#liveStart','#liveStop','#liveFields','#liveSource']:
                    box=page.locator(selector).bounding_box();assert box['height']>=44,(width,height,selector,box)
                assert page.locator('#liveFields').evaluate('e=>getComputedStyle(e).fontSize')=='16px'
            page.screenshot(path=str(out/(engine+'.png')));checks.append('320/375/390 portrait and 844 landscape; original menus; 44px hit targets and 16px input text')
            page.locator('#closeExperimentTools').click();assert page.locator('.mobile-sheet[open]').count()==0;assert not errors,errors;context.close();browser.close()
    finally:server.shutdown();server.server_close();(out/(os.environ.get('FLUX_TEST_ENGINE','chromium')+'.json')).write_text(json.dumps({'checks':checks,'errors':errors,'hardware':'not exercised; simulated UART API and actual browser workers'},ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS mobile-first workflow chains:',len(checks))
if __name__=='__main__':main()
