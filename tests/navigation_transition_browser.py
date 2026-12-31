"""Real browser history races with the production navigation/task selector scripts."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright,expect
import os,json
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/navigation-transitions'/os.environ.get('FLUX_BROWSER','chromium');OUT.mkdir(parents=True,exist_ok=True)
HEALTH=b'<!doctype html><meta charset="utf-8"><title>Device health</title><h1 id="healthReady">Device health</h1>'
RESULTS=[]
HTML='''<!doctype html><meta charset="utf-8"><aside class="rail"><nav></nav></aside>
<button id="open" onclick="sdDialog.showModal()">SD 卡资源</button>
<dialog id="sdDialog"><button id="close" onclick="sdDialog.close()">关闭</button></dialog>
<input id="draft" aria-label="草稿" value="original draft"><a id="health" href="/health">设备健康中心</a><a id="newTab" href="/health" target="_blank">新窗口</a><script>
var S={tab:'studio'};function showTab(t){S.tab=t}function scheduleDraw(){}function toast(){}
window.FluxCatalog={profiles:{soc:{id:'soc',label:'SOC 估计'},soh:{id:'soh',label:'SOH 估计'}}};
</script><script defer src="/task-context.js"></script><script defer src="/navigation.js"></script>'''
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        name=self.path.split('?')[0].lstrip('/')
        if name in ('navigation.js','task-context.js'):data=(ROOT/'runtime/site'/name).read_bytes()
        elif name=='health':data=HEALTH
        elif name=='asset.txt':data=b'generated download fixture'
        elif name=='':data=HTML.encode()
        else:self.send_error(404);return
        content_type='text/plain' if name=='asset.txt' else 'application/javascript' if name.endswith('.js') else 'text/html; charset=utf-8'
        self.send_response(200);self.send_header('Content-Type',content_type);self.send_header('Content-Length',str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
def passed(case,page):
    RESULTS.append({'id':case,'status':'passed','path':urlsplit(page.url).path,'query':urlsplit(page.url).query,'hash':urlsplit(page.url).fragment})
    (OUT/'progress.json').write_text(json.dumps(RESULTS,ensure_ascii=False,indent=2),encoding='utf-8')
    page.context.tracing.stop();page.close()
try:
    with sync_playwright() as pw:
        engine=os.environ.get('FLUX_BROWSER','chromium');b=getattr(pw,engine).launch()
        try:
            for case in ('native-form-close','destination-document','unknown-destination','queued-close-switch','pending-back-switch','pending-back-link','normal-back','normal-forward','page-back-forward','cancel-leave','download-link','blob-download','cancel-twice-retry','accept-leave','keyboard-link','new-tab-link','link-bypass-contract','pending-timeout-retry','pending-timeout-new-choice'):
                print('CASE '+case,flush=True)
                p=b.new_page();p.context.tracing.start(screenshots=True,snapshots=True,sources=True);errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
                p.goto(base+'/');p.wait_for_selector('#taskProfile')
                if case=='native-form-close':
                    p.evaluate('''()=>{const form=document.createElement('form');form.method='dialog';form.innerHTML='<button id="formCancel" value="cancel">取消</button><button id="formConfirm" value="end">确认结束</button>';sdDialog.append(form)}''')
                    for button,value in [('formCancel','cancel'),('formConfirm','end')]:
                        p.click('#open');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.includes("sdDialog")')
                        p.click('#'+button);expect(p.locator('#sdDialog')).not_to_be_visible()
                        p.wait_for_function('!history.state.fluxscopeNavigation.dialogs.length',timeout=5000)
                        assert p.locator('#sdDialog').evaluate('e=>e.returnValue')==value
                    # A closed confirmation must not consume the next browser Back.
                    p.click('#health');p.wait_for_url('**/health');p.go_back();expect(p.locator('#taskProfile')).to_have_value('soc');expect(p.locator('#sdDialog')).not_to_be_visible()
                    assert not errors,errors;passed(case,p);continue
                if case=='unknown-destination':
                    response=p.goto(base+'/missing-page');assert response.status==404
                    assert p.locator('#taskProfile,#healthReady,#sdDialog').count()==0
                    assert not urlsplit(p.url).fragment
                    passed(case,p);continue
                if case=='destination-document':
                    # Health is a different document; it must not install observatory history hooks.
                    p.click('#health');p.wait_for_load_state('load')
                    expect(p.locator('#healthReady')).to_be_visible()
                    assert urlsplit(p.url).path=='/health' and not urlsplit(p.url).fragment,p.url
                    assert p.locator('#taskProfile,#sdDialog').count()==0
                    passed(case,p);continue
                if case=='keyboard-link':
                    p.locator('#health').focus();p.keyboard.press('Enter');p.wait_for_url('**/health')
                    expect(p.locator('#healthReady')).to_be_visible();passed(case,p);continue
                if case=='page-back-forward':
                    p.click('#health');p.wait_for_url('**/health');expect(p.locator('#healthReady')).to_be_visible()
                    p.go_back();expect(p.locator('#taskProfile')).to_have_value('soc')
                    p.go_forward();expect(p.locator('#healthReady')).to_be_visible()
                    p.go_back();expect(p.locator('#taskProfile')).to_have_value('soc')
                    p.click('#health');p.wait_for_url('**/health');expect(p.locator('#healthReady')).to_be_visible()
                    passed(case,p);continue
                if case=='blob-download':
                    p.evaluate('()=>{const a=document.createElement("a");a.id="blobDownload";a.href=URL.createObjectURL(new Blob(["navigation download"]));a.download="navigation.txt";a.textContent="下载";document.body.append(a)}')
                    with p.expect_download() as download:p.click('#blobDownload')
                    assert download.value.suggested_filename=='navigation.txt' and download.value.path().read_bytes()==b'navigation download'
                    assert urlsplit(p.url).path=='/'
                    passed(case,p);continue
                if case=='link-bypass-contract':
                    # Synthetic modifier events test interception only; real keyboard/new-tab/downloads have separate cases.
                    actual=p.evaluate('''()=>{let calls=[];FluxNavigation.navigate=async href=>{calls.push(href)};
                      document.addEventListener('click',e=>{window.lastDefault=e.defaultPrevented;e.preventDefault()});
                      const a=document.getElementById('health'),rows=[];
                      for(const options of [{ctrlKey:true},{metaKey:true},{shiftKey:true},{altKey:true},{button:1}]){
                        calls=[];a.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,...options}));rows.push({calls:calls.length,prevented:lastDefault});}
                      a.setAttribute('download','');calls=[];a.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));rows.push({calls:calls.length,prevented:lastDefault});a.removeAttribute('download');
                      a.href='mailto:fixture@example.invalid';calls=[];a.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));rows.push({calls:calls.length,prevented:lastDefault});
                      a.href='#local';calls=[];a.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));rows.push({calls:calls.length,prevented:lastDefault});
                      return rows;}''')
                    assert actual==[{'calls':0,'prevented':False}]*8,actual
                    passed(case,p);continue
                if case=='new-tab-link':
                    with p.expect_popup() as popup:p.click('#newTab')
                    child=popup.value;child.wait_for_load_state('load');expect(child.locator('#healthReady')).to_be_visible()
                    assert urlsplit(p.url).path=='/' and p.locator('#taskProfile').count()==1
                    child.close();passed(case,p);continue
                if case in ('cancel-twice-retry','accept-leave'):
                    dialogs=[]
                    def decide(dialog):
                        dialogs.append(dialog.type)
                        if case=='accept-leave':dialog.accept()
                        else:dialog.dismiss()
                    p.on('dialog',decide);p.locator('#draft').fill('saved draft 1.25')
                    p.evaluate('()=>{window.onbeforeunload=e=>{e.preventDefault();e.returnValue=""}}')
                    if case=='accept-leave':
                        p.click('#health');p.wait_for_url('**/health');expect(p.locator('#healthReady')).to_be_visible()
                        assert dialogs==['beforeunload'];passed(case,p);continue
                    for _ in range(2):
                        with p.expect_event('dialog',timeout=5000):p.click('#health')
                        expect(p.locator('#draft')).to_have_value('saved draft 1.25')
                        assert urlsplit(p.url).path=='/' and p.evaluate('S.tab')=='studio'
                    assert dialogs==['beforeunload','beforeunload']
                    p.evaluate('window.onbeforeunload=null');p.click('#health');p.wait_for_url('**/health')
                    expect(p.locator('#healthReady')).to_be_visible();passed(case,p);continue
                if case=='download-link':
                    p.evaluate('()=>{const a=document.createElement("a");a.id="download";a.href="/asset.txt";a.setAttribute("download","");a.textContent="下载";document.body.append(a)}')
                    with p.expect_download() as download:p.click('#download')
                    assert download.value.suggested_filename=='asset.txt' and '/asset.txt' not in p.url
                    assert not errors,errors;passed(case,p);continue
                if case=='cancel-leave':
                    seen=[]
                    def cancel_dialog(dialog):
                        seen.append(dialog.type)
                        dialog.dismiss()
                        p.evaluate('window.testDialogDismissed=true')
                    p.on('dialog',cancel_dialog)
                    # Establish prior user activation before arming beforeunload.
                    p.click('#open');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.length===1')
                    p.click('#close');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.length===0')
                    p.evaluate('()=>{window.onbeforeunload=e=>{e.preventDefault();e.returnValue=""}}')
                    with p.expect_event('dialog',timeout=5000):p.click('#health')
                    # Dialog events arrive before a callback finishes dismissing them.
                    # Confirm dismissal before attempting the explicit retry navigation.
                    p.wait_for_function('window.testDialogDismissed===true')
                    p.wait_for_function('location.pathname==="/"')
                    assert seen==['beforeunload'],seen
                    p.evaluate('window.onbeforeunload=null');p.click('#health');p.wait_for_url('**/health')
                    assert not errors,errors;passed(case,p);continue
                if case.startswith('pending'):
                    p.evaluate('''()=>{window.originalBack=history.back.bind(history);history.back=()=>{window.releaseBack=originalBack}}''')
                p.click('#open');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.includes("sdDialog")')
                if case in ('normal-back','normal-forward'):
                    p.go_back();expect(p.locator('#sdDialog')).not_to_be_visible();assert p.evaluate('S.tab')=='studio'
                    if case=='normal-forward':p.go_forward();expect(p.locator('#sdDialog')).to_be_visible()
                    else:p.click('#open')
                    p.wait_for_function('history.state.fluxscopeNavigation.dialogs.length===1');p.click('#close');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.length===0')
                elif case=='queued-close-switch':
                    p.evaluate('sdDialog.close();taskProfile.value="soh";taskProfile.dispatchEvent(new Event("change"))')
                    p.wait_for_function('FLUX_TASK_PROFILE.id==="soh"');assert 'profile=soh' in p.url
                else:
                    p.click('#close');p.wait_for_function('!!window.releaseBack')
                    assert p.evaluate('typeof FluxNavigation?.navigate')=='function'
                    if case.startswith('pending-timeout'):
                        p.evaluate('()=>{window.navigationErrors=[];window.toast=(...args)=>navigationErrors.push(args)}')
                        p.click('#health');p.wait_for_function('navigationErrors.length===1')
                        assert p.evaluate('navigationErrors[0][0]')=='页面跳转失败，请重试。',p.evaluate('navigationErrors')
                        assert urlsplit(p.url).path=='/' and p.evaluate('FLUX_TASK_PROFILE.id')=='soc'
                        if case=='pending-timeout-new-choice':p.select_option('#taskProfile','soh')
                        p.evaluate('releaseBack()')
                        if case=='pending-timeout-new-choice':
                            p.wait_for_function('FLUX_TASK_PROFILE.id==="soh"');assert '/health' not in p.url
                        else:
                            p.click('#health');p.wait_for_url('**/health');expect(p.locator('#healthReady')).to_be_visible()
                        assert not errors,errors;passed(case,p);continue
                    if case=='pending-back-switch':p.select_option('#taskProfile','soh')
                    else:p.click('#health')
                    assert p.evaluate('FLUX_TASK_PROFILE.id')=='soc' and '/health' not in p.url
                    p.evaluate('releaseBack()')
                    if case=='pending-back-switch':p.wait_for_function('FLUX_TASK_PROFILE.id==="soh"')
                    else:p.wait_for_url('**/health')
                assert not errors,errors;passed(case,p)
            (OUT/'result.json').write_text(json.dumps({'engine':engine,'environment':'Actual browser, original navigation/task-context; synthetic source/destination HTTP documents; no physical ESP32','cases':RESULTS},ensure_ascii=False,indent=2),encoding='utf-8')
        except BaseException:
            if 'p' in globals() and not p.is_closed():
                try:
                    state=p.evaluate('()=>({url:location.href,ready:document.readyState,history:history.state,profile:window.FLUX_TASK_PROFILE?.id,health:!!document.getElementById("healthReady"),observatory:!!document.getElementById("taskProfile")})')
                    (OUT/'failure.json').write_text(json.dumps({'case':case,'state':state,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
                    p.screenshot(path=str(OUT/'failure.png'),full_page=True)
                    p.context.tracing.stop(path=str(OUT/'failure-trace.zip'))
                except Exception as evidence_error:(OUT/'evidence-error.txt').write_text(repr(evidence_error),encoding='utf-8')
            raise
        b.close();print('PASS '+engine+': queued/pending modal history vs workspace/external navigation; ordinary back/close remains correct')
finally:
    server.shutdown();server.server_close()
