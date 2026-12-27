"""Synthetic device HTTP, actual recording UI and byte-verified archive import. No physical UART claim."""
import hashlib,io,json,os,sys,tempfile,zipfile
from pathlib import Path
from http.server import ThreadingHTTPServer
from threading import Thread,Event
from urllib.parse import parse_qs,urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host

def main(saved_state='stopped'):
    rid='a'*32;data=b'{"seq":0,"receive_us":1000000,"line":"1.2345678901234567,2"}\n{"seq":1,"receive_us":2000000,"line":"3,4"}\n';digest=hashlib.sha256(data).hexdigest()
    meta={'format':'fluxscope.recording.v1','id':rid,'name':'构造独立记录','source_id':'instrument-user-template','state':saved_state,'receive_clock':'esp32.boot.monotonic_us','fields':['pressure','speed'],'header_line':'pressure,speed','committed_samples':2,'chunks':[{'index':0,'bytes':len(data),'sha256':digest,'samples':2,'first_seq':0,'last_seq':1}]}
    state={'active':False,'id':rid,'name':meta['name'],'state':'idle','reason':'','committed_samples':0,'committed_bytes':0,'remaining_seconds':3600};calls=[];deleted=[];ejected=False
    delayed=[False];entered=Event();release=Event()
    class Handler(host.Handler):
        def do_GET(self):
            u=urlsplit(self.path);q=parse_qs(u.query)
            if u.path=='/api/record/status':return self.send(200,dict(state))
            if u.path=='/api/sd/archive':
                if ejected:return self.send(409,{'error':'SD_EJECTED'})
                if delayed[0]:delayed[0]=False;entered.set();release.wait(5)
                try:return self.send(200,{'format':'fluxscope.sd-archive.v1','kind':'recordings','generation':7,'available_bytes':128*1024**2,'total_bytes':2*1024**3,'items':[] if deleted else [{'id':rid,'kind':'recordings','name':meta['name'],'state':saved_state,'bytes':len(data),'committed_bytes':len(data),'created_at':None}],'more':False,'cursor':1})
                except (BrokenPipeError,ConnectionResetError):return
            if u.path=='/api/sd/archive/blob':return self.send(200,data if 'chunk' in q else meta)
            return super().do_GET()
        def do_POST(self):
            u=urlsplit(self.path)
            if u.path in ('/api/record/session','/api/sd/archive/remove'):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));calls.append((u.path,body))
                if u.path=='/api/sd/archive/remove':deleted.append(body);return self.send(200,{'removed':True,'generation':8})
                if body['action']=='start':state.update(active=True,state='armed')
                else:state.update(active=False,state=saved_state,committed_samples=2,committed_bytes=len(data))
                return self.send(200,dict(state))
            return super().do_POST()
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();errors=[]
    try:
        with sync_playwright() as pw,tempfile.TemporaryDirectory() as tmp:
            browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();page=browser.new_page(accept_downloads=True);page.add_init_script("window.FluxDeviceConnection={verify:async()=>({device_id:'synthetic-device',version:'1.2.32',cloud_url:''})};");page.on('pageerror',lambda e:errors.append(str(e)));accept=[True];page.on('dialog',lambda d:d.accept() if accept[0] else d.dismiss())
            try:
                page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh');page.wait_for_function('window.FluxRecordingUI');page.locator('#experimentToolsOpen').click();page.locator('#toolTab-live').click();page.locator('#recordingTools summary').click();page.locator('#recordingProbe').click();expect(page.locator('#recordingControls')).to_be_visible();page.fill('#liveFields','pressure,speed');page.select_option('#livePin','4');page.fill('#recordingName',meta['name']);page.fill('#recordingSource',meta['source_id']);page.check('#recordingTrigger');page.fill('#recordingTriggerField','pressure');page.fill('#recordingThreshold','10');accept[0]=False;page.locator('#recordingStart').click();assert not calls;accept[0]=True
                page.locator('#recordingStart').click();expect(page.locator('#recordingStart')).to_be_disabled();expect(page.locator('#recordingStop')).to_be_enabled();assert calls[0][1]['max_bytes']==64*1024**2 and calls[0][1]['trigger']['field']=='pressure'
                page.locator('#closeExperimentTools').click();assert state['active'];assert len(calls)==1;page.locator('#experimentToolsOpen').click();page.locator('#toolTab-live').click();page.locator('#recordingProbe').click();page.locator('#recordingStop').click();expect(page.locator('#recordingStop')).to_be_disabled();expect(page.locator('#recordingStart')).to_be_enabled();assert len(calls)==2
                delayed[0]=True;page.locator('#archiveRefresh').click();expect(page.locator('#archiveCancel')).to_be_enabled();expect(page.locator('#archiveKind')).to_be_disabled();assert entered.wait(2)
                page.locator('#archiveCancel').click();expect(page.locator('#recordingMessage')).to_contain_text('已取消');expect(page.locator('#archiveRefresh')).to_be_enabled();expect(page.locator('#archiveCancel')).to_be_disabled();release.set();assert page.locator('#archiveItems').locator('article').count()==0
                page.locator('#archiveRefresh').click();page.wait_for_selector('#archiveItems article');
                with page.expect_download() as dl:page.locator('#archiveItems button').filter(has_text='下载').click()
                with zipfile.ZipFile(dl.value.path()) as z:assert z.read('chunk-00000.jsonl')==data;assert json.loads(z.read('recording.json'))['id']==rid
                page.locator('#archiveItems button').filter(has_text='加载曲线').click();page.wait_for_function('S.run?.startsWith("RUN_recording_")&&S.points.length===2');assert page.evaluate('S.points[0].features[0]')==1.2345678901234567;assert page.evaluate('S.points.every(p=>p.prediction===null&&p.truth===null)');assert page.evaluate('S.points.map(p=>p.receive_time)')==[1,2];assert page.evaluate('S.points.every(p=>p.sample_time===null)');assert page.evaluate('S.summary.status')==saved_state
                page.locator('#experimentToolsOpen').click();page.locator('#toolTab-live').click();page.locator('#archiveRefresh').click();page.locator('#archiveItems button').filter(has_text='删除').click();page.wait_for_function('document.getElementById("archiveItems").children.length===0');assert deleted==[{'kind':'recordings','id':rid,'generation':7,'confirm':True}]
                for width in [320,375,680,768,1024,1440,720]:
                    page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(40);assert page.locator('#workflowLivePanel').evaluate('e=>e.scrollWidth<=e.clientWidth+1'),width
                expect(page.locator('#archiveCancel')).to_be_disabled()
                out=ROOT/'reports/recording-browser';out.mkdir(exist_ok=True)
                page.set_viewport_size({'width':375,'height':812});page.screenshot(path=str(out/'recording-mobile.png'))
                page.set_viewport_size({'width':1440,'height':900});page.screenshot(path=str(out/'recording-desktop.png'))
                assert not errors,errors
            except Exception:
                print(page.evaluate('({message:document.getElementById("recordingMessage")?.textContent,state:document.getElementById("recordingState")?.textContent})'));raise
            finally:browser.close()
    finally:server.shutdown();server.server_close()
    print('PASS synthetic-device recording UI: confirmation cancel/start/close/still active/explicit stop, byte-exact archive ZIP, original values and unknown source clock, scoped delete, six widths')
if __name__=='__main__':
    main();main('failed')
