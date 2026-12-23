"""Real browser history races with the production navigation/task selector scripts."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright,expect
import os
ROOT=Path(__file__).resolve().parents[1]
HTML='''<!doctype html><meta charset="utf-8"><aside class="rail"><nav></nav></aside>
<button id="open" onclick="sdDialog.showModal()">SD 卡资源</button>
<dialog id="sdDialog"><button id="close" onclick="sdDialog.close()">关闭</button></dialog>
<a id="health" href="/health">设备健康中心</a><script>
var S={tab:'studio'};function showTab(t){S.tab=t}function scheduleDraw(){}function toast(){}
window.FluxCatalog={profiles:{soc:{id:'soc',label:'SOC 估计'},soh:{id:'soh',label:'SOH 估计'}}};
</script><script defer src="/task-context.js"></script><script defer src="/navigation.js"></script>'''
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        name=self.path.split('?')[0].lstrip('/')
        data=(ROOT/'runtime/site'/name).read_bytes() if name in ('navigation.js','task-context.js') else HTML.encode()
        if name=='asset.txt':data=b'generated download fixture'
        content_type='text/plain' if name=='asset.txt' else 'application/javascript' if name.endswith('.js') else 'text/html; charset=utf-8'
        self.send_response(200);self.send_header('Content-Type',content_type);self.send_header('Content-Length',str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
try:
    with sync_playwright() as pw:
        engine=os.environ.get('FLUX_BROWSER','chromium');b=getattr(pw,engine).launch()
        for case in ('queued-close-switch','pending-back-switch','pending-back-link','normal-back','cancel-leave','download-link'):
            print('CASE '+case,flush=True)
            p=b.new_page();errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
            p.goto(base+'/');p.wait_for_selector('#taskProfile')
            if case=='download-link':
                p.evaluate('()=>{const a=document.createElement("a");a.id="download";a.href="/asset.txt";a.setAttribute("download","");a.textContent="下载";document.body.append(a)}')
                with p.expect_download() as download:p.click('#download')
                assert download.value.suggested_filename=='asset.txt' and '/asset.txt' not in p.url
                assert not errors,errors;p.close();continue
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
                assert not errors,errors;p.close();continue
            if case.startswith('pending'):
                p.evaluate('''()=>{window.originalBack=history.back.bind(history);history.back=()=>{window.releaseBack=originalBack}}''')
            p.click('#open');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.includes("sdDialog")')
            if case=='normal-back':
                p.go_back();expect(p.locator('#sdDialog')).not_to_be_visible();assert p.evaluate('S.tab')=='studio'
                p.click('#open');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.length===1');p.click('#close');p.wait_for_function('history.state.fluxscopeNavigation.dialogs.length===0')
            elif case=='queued-close-switch':
                p.evaluate('sdDialog.close();taskProfile.value="soh";taskProfile.dispatchEvent(new Event("change"))')
                p.wait_for_function('FLUX_TASK_PROFILE.id==="soh"');assert 'profile=soh' in p.url
            else:
                p.click('#close');p.wait_for_function('!!window.releaseBack')
                assert p.evaluate('typeof FluxNavigation?.navigate')=='function'
                if case=='pending-back-switch':p.select_option('#taskProfile','soh')
                else:p.click('#health')
                assert p.evaluate('FLUX_TASK_PROFILE.id')=='soc' and '/health' not in p.url
                p.evaluate('releaseBack()')
                if case=='pending-back-switch':p.wait_for_function('FLUX_TASK_PROFILE.id==="soh"')
                else:p.wait_for_url('**/health')
            assert not errors,errors;p.close()
        b.close();print('PASS '+engine+': queued/pending modal history vs workspace/external navigation; ordinary back/close remains correct')
finally:server.shutdown();server.server_close()
