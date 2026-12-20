"""Real generated curves, real worker jobs and actual experimental-tool buttons."""
import sys,os,json,copy,base64,struct,csv,io
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host
second=copy.deepcopy(host.MODEL);second['tensors']['regressor.3.bias']['data']=base64.b64encode(struct.pack('<f',.82)).decode()
weight=copy.deepcopy(host.CATALOG['weights'][0]);weight.update(id='synthetic-weight-2',name='构造权重2',path='library/model2.flux.json');host.CATALOG['weights'].append(weight)


class Handler(host.Handler):
    def do_GET(self):
        if urlsplit(self.path).path=='/fluxscope/library/model2.flux.json':return self.send(200,second)
        super().do_GET()


def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();out=ROOT/'reports/experiment-tools';out.mkdir(parents=True,exist_ok=True);errors=[];checks=[]
    try:
        with sync_playwright() as pw:
            channel=os.environ.get('FLUX_TEST_BROWSER');browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch(**({'channel':channel} if channel and os.environ.get('FLUX_TEST_ENGINE','chromium')=='chromium' else {}));page=browser.new_page(viewport={'width':1440,'height':900});page.on('pageerror',lambda e:errors.append(str(e)));decision={'accept':True};page.on('dialog',lambda d:d.accept() if decision['accept'] else d.dismiss())
            page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh');page.wait_for_function('window.sohProfile?.state.task!=null&&!!window.FluxExperimentTools')
            for ident in ['synthetic-weight','synthetic-weight-2']:
                page.select_option('#weightSelect',ident);page.wait_for_function('(id)=>sohProfile.state.weight.id===id',arg=ident);page.locator('#startBtn').click();page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9')
            page.locator('#experimentToolsOpen').click();page.locator('#reloadComparison').click();page.wait_for_function('FluxExperimentTools.state.records.length===2&&!!FluxExperimentTools.state.comparison')
            assert page.evaluate('FluxExperimentTools.state.comparison.length')==3
            rows=page.evaluate('FluxExperimentTools.state.comparison');assert all(r[-2]==9 for r in rows[1:]),rows
            with page.expect_download() as dl:page.locator('#exportComparison').click()
            assert len(list(csv.reader(io.StringIO(Path(dl.value.path()).read_text(encoding='utf-8-sig')))))==3;checks.append('comparison uses two actual worker runs and nine common scored samples')
            page.locator('[data-tool-tab="alerts"]').click();page.select_option('#alertRecord','@current');page.locator('#alertUpper').fill('81');page.locator('#alertForm .primary').click();page.wait_for_function('FluxExperimentTools.state.events.length===9');page.locator('[data-alert="0"]').click();assert '异常区间' in page.locator('#rangeResult').inner_text();checks.append('real current values produce independently expected sparse events; locate opens actual interval')
            page.locator('[data-tool-tab="plans"]').click();page.locator('#planName').fill('双权重实际推理');page.locator('[data-plan-weight=""]').count()
            for ident in ['synthetic-weight','synthetic-weight-2']:page.locator('[data-plan-weight][value="'+ident+'"]').check()
            page.locator('#savePlan').click();page.wait_for_function('FluxExperimentTools.state.plans.length===1');snapshot=page.evaluate('FluxExperimentTools.state.plans[0]');assert 'python' not in snapshot['request'] and 'trusted_model' not in snapshot['request']
            page.locator('#enqueuePlan').click();page.wait_for_function('FluxExperimentTools.state.jobs.length===2');page.locator('[data-tool-tab="queue"]').click();page.locator('[data-up="1"]').click();assert page.evaluate('FluxExperimentTools.state.jobs[0].weight')=='synthetic-weight-2'
            page.locator('#queueStart').click();page.wait_for_function('FluxExperimentTools.state.jobs.every(j=>j.status==="completed")',timeout=30000)
            jobs=page.evaluate('FluxExperimentTools.state.jobs');assert len({j['run'] for j in jobs})==2
            actual=page.evaluate('async ids=>Promise.all(ids.map(id=>api("/api/run?id="+id)))',[j['run'] for j in jobs]);assert all(r['summary']['processed']==9 and r['summary']['MAPE'] is not None for r in actual)
            assert abs(actual[0]['points'][0]['prediction']-82)<1e-4 and abs(actual[1]['points'][0]['prediction']-80)<1e-4;checks.append('saved real configurations, reorder, serial distinct jobs and preserved real metrics')
            page.locator('[data-tool-tab="quality"]').click();page.locator('#checkDataQuality').click();expect(page.locator('#qualityResult')).to_contain_text('9 行');assert page.locator('#qualityTable tr').count()==5;checks.append('actual dataset quality inspection covers all declared inputs')
            page.locator('[data-tool-tab="range"]').click();page.locator('#rangeStart').fill('0');page.locator('#rangeEnd').fill('10');page.locator('#analyzeRange').click();expect(page.locator('#rangeResult')).to_contain_text('区间 11 点 · 评分 3 点');checks.append('range distinguishes full display points and original scored predictions')
            page.locator('[data-tool-tab="notes"]').click();page.locator('#annotationText').fill('负载切换');page.locator('#addAnnotation').click();expect(page.locator('#annotationList')).to_contain_text('负载切换')
            with page.expect_download() as dl:page.locator('#exportAnnotations').click()
            notes=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert notes['notes'][0]['group']=='1' and notes['notes'][0]['position']==40;checks.append('annotation export retains actual run, group and original display position')
            for width in [320,375,680,768,1024,1440]:
                page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(70);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width;assert page.locator('#experimentTools').evaluate('e=>e.scrollWidth<=e.clientWidth+1'),width
            page.set_viewport_size({'width':1440,'height':900});page.screenshot(path=str(out/'tools-desktop.png'));page.locator('#presentMode').click();expect(page.locator('#exitPresentation')).to_be_visible();assert page.locator('.rail').is_visible()==False;page.locator('#exitPresentation').click();assert page.locator('.rail').is_visible();checks.append('responsive tool layout and reversible presentation mode')
            # Updating a saved plan cannot mutate jobs that were already queued.
            page.locator('#experimentToolsOpen').click();page.locator('#closeExperimentTools').click();page.locator('#speedRange').fill('2');page.locator('#speedRange').dispatch_event('input');page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="plans"]').click();page.locator('#savePlan').click()
            assert page.evaluate('FluxExperimentTools.state.plans[0].request.speed')=='1';assert all(j['snapshot']['request']['speed']=='max' for j in page.evaluate('FluxExperimentTools.state.jobs'))
            page.locator('#enqueuePlan').click();page.locator('[data-tool-tab="queue"]').click();page.locator('#queueStart').click();page.wait_for_function('FluxExperimentTools.state.jobs.some(j=>j.status==="running"&&j.run)')
            page.locator('#queuePause').click();page.wait_for_function('FluxExperimentTools.state.paused');active=page.evaluate('FluxExperimentTools.state.jobs.find(j=>j.status==="paused").run')
            paused=page.evaluate('async id=>api("/api/run?id="+id)',active);assert paused['control']['paused'] is True;count=len(paused['points']);page.wait_for_timeout(250);assert page.evaluate('async id=>(await api("/api/run?id="+id)).points.length',active)<=count+1
            decision['accept']=False;page.locator('#queueStop').click();assert page.evaluate('FluxExperimentTools.state.queue&&FluxExperimentTools.state.paused');decision['accept']=True;page.locator('#queueStop').click();page.wait_for_function('!FluxExperimentTools.state.queue');assert all(j['status'] in ['completed','cancelled'] for j in page.evaluate('FluxExperimentTools.state.jobs'))
            before=page.evaluate('FluxExperimentTools.state.jobs.length');decision['accept']=False;page.locator('#queueClear').click();assert page.evaluate('FluxExperimentTools.state.jobs.length')==before;decision['accept']=True;page.locator('#queueClear').click();assert page.evaluate('FluxExperimentTools.state.jobs.length')==0
            checks.append('plan snapshots, actual worker pause, cancelled stop, explicit stop and selective clear')
            # Refresh destroys a browser Worker. Recovery must report interruption,
            # then require an explicit retry instead of claiming a completed job.
            page.locator('[data-tool-tab="plans"]').click();page.locator('[data-plan-weight][value="synthetic-weight-2"]').uncheck();page.locator('#savePlan').click();page.locator('#enqueuePlan').click();page.locator('[data-tool-tab="queue"]').click();page.locator('#queueStart').click();page.wait_for_function('FluxExperimentTools.state.jobs[0]?.run!=null');lost=page.evaluate('FluxExperimentTools.state.jobs[0].run');page.reload();page.wait_for_function('!!window.FluxExperimentTools&&window.sohProfile?.state.task!=null');page.wait_for_timeout(200)
            assert page.evaluate('FluxExperimentTools.state.queue') is False;assert page.evaluate('FluxExperimentTools.state.jobs[0].status')=='interrupted'
            page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="queue"]').click();page.locator('#queueStart').click();page.wait_for_function('FluxExperimentTools.state.jobs[0].status==="failed"');assert page.evaluate('FluxExperimentTools.state.jobs[0].run==null')
            page.locator('[data-retry="0"]').click();page.locator('#queueStart').click();page.wait_for_function('FluxExperimentTools.state.jobs[0].status==="completed"',timeout=30000);assert page.evaluate('FluxExperimentTools.state.jobs[0].run')!=lost;checks.append('refresh marks lost browser computation interrupted; recovery and explicit retry create a real new run')
            page.locator('#closeExperimentTools').click();assert not errors,errors
            # Exercise secondary actions against real saved configurations and jobs.
            page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="plans"]').click();plan=page.evaluate('FluxExperimentTools.state.plans[0]');page.select_option('#savedPlan',plan['id'])
            with page.expect_download() as dl:page.locator('#exportPlan').click()
            exported=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert exported['format']=='fluxscope.plan.v1' and exported['plan']['request']==plan['request']
            page.locator('[data-tool-tab="alerts"]').click();page.locator('#alertUpper').fill('99');page.locator('#closeExperimentTools').click();page.locator('#speedRange').fill('6');page.locator('#speedRange').dispatch_event('input');before=len(page.evaluate('async()=>api("/api/history")'))
            page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="plans"]').click();page.locator('#restorePlan').click();page.wait_for_function('(speed)=>document.querySelector("#speedRange").value===["0.1","0.5","1","2","5","20","max"].indexOf(speed).toString()',arg=plan['request']['speed']);assert len(page.evaluate('async()=>api("/api/history")'))==before;assert page.locator('#alertUpper').input_value()=='81'
            page.select_option('#savedPlan','');page.locator('#planName').fill('可删除方案');page.locator('#savePlan').click();page.wait_for_function('FluxExperimentTools.state.plans.length===2');page.locator('#enqueuePlan').click();waiting=page.evaluate('FluxExperimentTools.state.jobs.filter(j=>j.status==="waiting").length');assert waiting==1
            decision['accept']=False;page.locator('#deletePlan').click();assert page.evaluate('FluxExperimentTools.state.plans.length')==2;decision['accept']=True;page.locator('#deletePlan').click();assert page.evaluate('FluxExperimentTools.state.plans.length')==1;assert page.evaluate('FluxExperimentTools.state.jobs.filter(j=>j.status==="waiting").length')==waiting
            page.locator('[data-tool-tab="queue"]').click();page.select_option('#queuePolicy','continue');page.locator('[data-remove]').click();assert page.evaluate('FluxExperimentTools.state.jobs.filter(j=>j.status==="waiting").length')==0;page.locator('#closeExperimentTools').click();checks.append('plan export, actual configuration restore without execution, cancelled/confirmed deletion, queue snapshot retention, failure policy and waiting-item removal')
            # An explicit submit failure must respect the selected continue policy.
            page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="plans"]').click();page.select_option('#savedPlan',plan['id'])
            for ident in ['synthetic-weight','synthetic-weight-2']:page.locator('[data-plan-weight][value="'+ident+'"]').check()
            page.locator('#savePlan').click();page.locator('#enqueuePlan').click();page.locator('[data-tool-tab="queue"]').click();page.select_option('#queuePolicy','continue');before=len(page.evaluate('async()=>api("/api/history")'))
            page.evaluate('()=>{const native=window.fetch;window.testFetchBefore=native;let once=true;window.fetch=async(...a)=>{if(once&&String(a[0]).includes("/api/start")){once=false;return new Response(JSON.stringify({error:"test explicit submit failure"}),{status:400,headers:{"Content-Type":"application/json"}})}return native(...a)}}');page.locator('#queueStart').click();page.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs.at(-1).status==="completed"');assert page.evaluate('FluxExperimentTools.state.jobs.at(-2).status')=='failed';assert len(page.evaluate('async()=>api("/api/history")'))==before+1
            last=page.evaluate('async()=>api("/api/run?id="+FluxExperimentTools.state.jobs.at(-1).run)');assert last['summary']['processed']==9 and abs(last['points'][0]['prediction']-82)<1e-4;page.evaluate('window.fetch=window.testFetchBefore;delete window.testFetchBefore');page.locator('#closeExperimentTools').click();checks.append('explicit submit failure continues to exactly one real next job and preserves failed status')
            # Lose the response after the real worker starts; never submit it twice.
            page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="plans"]').click();page.select_option('#savedPlan',plan['id']);page.locator('#enqueuePlan').click();page.locator('[data-tool-tab="queue"]').click();before=len(page.evaluate('async()=>api("/api/history")'))
            page.evaluate('()=>{const native=window.fetch;window.testFetchBefore=native;let once=true;window.fetch=async(...a)=>{const r=await native(...a);if(once&&String(a[0]).includes("/api/start")){once=false;window.testAcceptedRun=(await r.clone().json()).id;throw new TypeError("test response lost after acceptance")}return r}}');page.locator('#queueStart').click();page.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs.some(j=>j.uncertain)');expect(page.locator('#queueStart')).to_be_disabled();assert page.evaluate('FluxExperimentTools.state.jobs.filter(j=>j.status==="waiting").length')==1
            for attempt in range(150):
                accepted=page.evaluate('async()=>api("/api/run?id="+window.testAcceptedRun)')
                if accepted['status']=='completed':break
                page.wait_for_timeout(100)
            else:raise AssertionError(('accepted worker did not finish',accepted['status']))
            page.set_viewport_size({'width':375,'height':812});page.wait_for_timeout(100);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');assert page.locator('[data-resolve]').evaluate('e=>{const a=e.getBoundingClientRect(),b=e.closest("article").getBoundingClientRect();return a.height>=44&&a.left>=b.left+12&&a.right<=b.right-12&&a.bottom<=b.bottom-12}');page.set_viewport_size({'width':1440,'height':900})
            assert len(page.evaluate('async()=>api("/api/history")'))==before+1;decision['accept']=False;page.locator('[data-resolve]').click();assert page.locator('[data-resolve]').count()==1;decision['accept']=True;page.locator('[data-resolve]').click();assert page.locator('[data-resolve]').count()==0;page.evaluate('window.fetch=window.testFetchBefore;delete window.testFetchBefore');page.locator('#queueStart').click();page.wait_for_function('!FluxExperimentTools.state.queue',timeout=30000);assert page.evaluate('FluxExperimentTools.state.jobs.at(-1).status')=='completed',page.evaluate('async()=>({jobs:FluxExperimentTools.state.jobs,accepted:window.testAcceptedRun,history:await api("/api/history"),message:document.querySelector("#experimentMessage").innerText})');assert len(page.evaluate('async()=>api("/api/history")'))==before+2;page.locator('#closeExperimentTools').click();checks.append('lost accepted response blocks every resubmit until explicit archive acknowledgment; original and next jobs each run once')
            # Independent groups and sparse original keys produce 171 distinct events.
            page.locator('#speedRange').fill('6');page.locator('#speedRange').dispatch_event('input')
            page.select_option('#sohMode','multi');page.locator('#startBtn').click();page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===171');page.locator('#experimentToolsOpen').click();page.locator('[data-tool-tab="alerts"]').click();page.select_option('#alertRecord','@current');page.locator('#alertUpper').fill('79');page.locator('#alertForm .primary').click();page.wait_for_function('FluxExperimentTools.state.events.length===171');expect(page.locator('#alertPageInfo')).to_have_text('1 / 9');page.locator('#alertNext').click();expect(page.locator('#alertPageInfo')).to_have_text('2 / 9');page.wait_for_timeout(1200);expect(page.locator('#alertPageInfo')).to_have_text('2 / 9');page.locator('#alertPrev').click();expect(page.locator('#alertPageInfo')).to_have_text('1 / 9')
            with page.expect_download() as dl:page.locator('#exportAlerts').click()
            exported=list(csv.reader(io.StringIO(Path(dl.value.path()).read_text(encoding='utf-8-sig'))));assert len(exported)==172 and len({r[1] for r in exported[1:]})==19
            page.locator('#alertUpper').fill('');page.locator('#alertError').fill('0');page.locator('#alertForm .primary').click();page.wait_for_function('FluxExperimentTools.state.events.length===171');assert all(e['kind']=='error' for e in page.evaluate('FluxExperimentTools.state.events'))
            page.locator('#alertError').fill('');page.locator('#alertLower').fill('83');page.locator('#alertForm .primary').click();page.wait_for_function('FluxExperimentTools.state.events.length===171');assert all(e['kind']=='lower' for e in page.evaluate('FluxExperimentTools.state.events'));page.locator('#alertConsecutive').fill('2');page.locator('#alertForm .primary').click();page.wait_for_function('FluxExperimentTools.state.events.length===0');expect(page.locator('#exportAlerts')).to_be_disabled()
            page.locator('[data-tool-tab="range"]').click();page.locator('#rangeStart').fill('0');page.locator('#rangeEnd').fill('10');page.locator('#analyzeRange').click()
            with page.expect_download() as dl:page.locator('#exportRange').click()
            exported=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert exported['rows']==11 and exported['metrics']['scored']==3 and exported['from']==0 and exported['to']==10
            page.locator('[data-tool-tab="notes"]').click();notes=page.evaluate('FluxExperimentTools.state.notes.length');assert notes==1;decision['accept']=False;page.locator('[data-note="0"]').click();assert page.evaluate('FluxExperimentTools.state.notes.length')==notes;decision['accept']=True;page.locator('[data-note="0"]').click();assert page.evaluate('FluxExperimentTools.state.notes.length')==0
            page.locator('#toolTab-notes').press('Home');expect(page.locator('#toolTab-compare')).to_have_attribute('aria-selected','true');page.locator('#toolTab-compare').press('End');expect(page.locator('#toolTab-notes')).to_have_attribute('aria-selected','true');page.locator('#closeExperimentTools').click();assert not errors,errors;checks.append('171 real grouped alert events, pagination/full CSV, lower/error/consecutive rules, range JSON, cancelled/confirmed annotation deletion and keyboard tabs')
            # Enter directly as a touch device; do not substitute desktop resizing.
            mobile=browser.new_context(**(pw.devices['iPhone 13'] if os.environ.get('FLUX_TEST_ENGINE')=='webkit' else {'viewport':{'width':390,'height':844},'has_touch':True} if os.environ.get('FLUX_TEST_ENGINE')=='firefox' else pw.devices['Pixel 7']));phone=mobile.new_page();phone.on('pageerror',lambda e:errors.append(str(e)));phone.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/');phone.wait_for_selector('#taskProfile');assert phone.locator('#taskProfile').input_value()=='soc';phone.select_option('#taskProfile','soh');phone.wait_for_function('window.sohProfile?.state.task!=null');phone.locator('.mobile-head-actions button',has_text='参数').click();expect(phone.locator('.mobile-sheet[open] #weightSelect')).to_be_visible();phone.locator('.mobile-sheet[open] .mobile-sheet-head button').click();phone.locator('#startBtn').click();phone.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9');phone.locator('.mobile-head-actions button',has_text='更多').click();phone.locator('#experimentToolsOpen').click();expect(phone.locator('#experimentTools')).to_be_visible();assert phone.locator('.mobile-sheet[open]').count()==0
            for label in ['compare','alerts','plans','queue','quality','range','notes']:
                phone.locator('[data-tool-tab="'+label+'"]').click();assert phone.evaluate('document.documentElement.scrollWidth<=innerWidth+1');assert phone.locator('#experimentTools').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
                if label=='alerts':
                    phone.select_option('#alertRecord','@current');phone.locator('#alertUpper').fill('79');phone.locator('#alertForm .primary').click();phone.wait_for_function('FluxExperimentTools.state.events.length===9')
                for theme in ('light','dark'):
                    phone.evaluate('theme=>document.documentElement.dataset.theme=theme',theme);phone.locator('[data-tool-tab="'+label+'"]').focus();phone.wait_for_timeout(180)
                    visual=phone.locator('[data-tool-tab="'+label+'"]').evaluate('e=>{const s=getComputedStyle(e),lum=c=>{const v=c.match(/[\\d.]+/g).slice(0,3).map(Number).map(x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4});return .2126*v[0]+.7152*v[1]+.0722*v[2]},a=lum(s.color),b=lum(s.backgroundColor);return {contrast:(Math.max(a,b)+.05)/(Math.min(a,b)+.05),opacity:Number(s.opacity),selected:e.getAttribute("aria-selected")}}')
                    assert visual['selected']=='true' and visual['opacity']==1 and visual['contrast']>=4.5,(theme,label,visual)
                phone.evaluate('document.documentElement.dataset.theme="light"');phone.wait_for_timeout(180)
            phone.screenshot(path=str(out/'tools-mobile.png'));phone.locator('#closeExperimentTools').click();assert phone.locator('.mobile-sheet[open]').count()==0;mobile.close();checks.append('mobile first entry, real parameter/more menus, all tool tabs and return navigation')
            assert not errors,errors;browser.close()
    finally:
        server.shutdown();(out/'report.json').write_text(json.dumps({'checks':checks,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS:',len(checks),'real experimental-tool behavior chains with generated CNN data')


if __name__=='__main__':main()
