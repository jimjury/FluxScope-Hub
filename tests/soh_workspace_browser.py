"""Real buttons + real synthetic CNN; SD HTTP here is explicitly simulated."""
import os,sys,json,time,copy,hashlib,base64,io,zipfile,csv,re
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
from soh_fixture import fixture
from ui_navigation_support import click_control,reveal_control
MODEL,PACKET,CATALOG=fixture();OUT=ROOT/'reports/soh-workspace';OUT.mkdir(parents=True,exist_ok=True)
encode=lambda v:json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()
FILES={'data':encode(PACKET),'model':encode(MODEL)};state={'mounted':False,'ejected':False,'mounts':0,'writes':[]}
CAT={'format':'fluxscope.sd.v1','generation':1,'resources':[]}
for rid,kind,path in [('data','dataset','datasets/experiment.json'),('model','model','models/cnn.flux.json')]:
    CAT['resources'].append({'id':rid,'kind':kind,'name':'构造实验 · '+kind,'path':path,'bytes':len(FILES[rid]),'sha256':hashlib.sha256(FILES[rid]).hexdigest(),
      **({'input_kind':'normalized'} if kind=='dataset' else {}),'metadata':{'task_profile':'soh','experiment_id':'synthetic-soh',**({'role':'experiment','target':'SOH','target_factor':100} if kind=='dataset' else {'model_name':'构造模型 · SOHUDA'})}})


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self,path):
        name=urlsplit(path).path.removeprefix('/fluxscope/').lstrip('/')
        return str(ROOT/'runtime/site'/name)
    def send(self,code,body,headers=None):
        if isinstance(body,(dict,list)):body=encode(body)
        if isinstance(body,str):body=body.encode()
        self.send_response(code)
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.send_header('Content-Length',str(len(body)));self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        u=urlsplit(self.path);q=parse_qs(u.query)
        if u.path=='/fluxscope/catalog.json':return self.send(200,CATALOG)
        if u.path=='/fluxscope/library/model.flux.json':return self.send(200,MODEL)
        if u.path=='/fluxscope/library/experiment.json':return self.send(200,PACKET)
        if u.path=='/api/sd/status':return self.send(200,state)
        if u.path=='/api/sd/catalog':return self.send(200,CAT) if state['mounted'] else self.send(409,'SD_EJECTED' if state['ejected'] else 'SD_NOT_MOUNTED')
        if u.path=='/api/sd/blob':
            if not state['mounted']:return self.send(409,'SD_EJECTED')
            rid=q['id'][0];raw=FILES[rid];a,b=map(int,re.fullmatch(r'bytes=(\d+)-(\d+)',self.headers['Range']).groups())
            return self.send(206,raw[a:b+1],{'Content-Range':f'bytes {a}-{b}/{len(raw)}'})
        return super().do_GET()
    def do_POST(self):
        raw=self.rfile.read(int(self.headers.get('Content-Length',0)))
        if self.path=='/api/sd/remount':state.update(mounted=True,ejected=False,mounts=state['mounts']+1);return self.send(200,{'mounted':True})
        if self.path=='/api/sd/eject':state.update(mounted=False,ejected=True);return self.send(200,{'mounted':False})
        if self.path=='/api/sd/results':
            assert hashlib.sha256(raw).hexdigest()==self.headers['X-Content-SHA256']
            with zipfile.ZipFile(io.BytesIO(raw)) as z:state['writes'].append({'metadata':json.loads(z.read('metadata.json')),'summary':json.loads(z.read('summary.json')),'rows':list(csv.DictReader(io.StringIO(z.read('predictions.csv').decode('utf-8-sig'))))})
            return self.send(200,{'ok':True,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'path':'/fluxscope/results/run-123-abcdef12.zip'})
        return self.send(200,{'ok':True})
    def log_message(self,*args):pass


def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();checks=[];errors=[];geometry=[];base=f'http://127.0.0.1:{server.server_port}/fluxscope/'
    try:
        with sync_playwright() as pw:
            channel=os.environ.get('FLUX_TEST_BROWSER');browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch(**({'channel':channel} if channel and os.environ.get('FLUX_TEST_ENGINE','chromium')=='chromium' else {}));page=browser.new_page(viewport={'width':1440,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
            def delay_last_script(route):
                time.sleep(.4);route.continue_()
            page.route('**/experiment-tools.js',delay_last_script)
            page.goto(base);page.wait_for_selector('#taskProfile');page.wait_for_function("!document.documentElement.classList.contains('workbench-loading')");assert not errors,errors
            assert page.locator('#taskProfile').input_value()=='soc';assert page.evaluate('S.catalog.models.length')==0
            page.evaluate('()=>{window.testOpen=window.open;window.testDownloads=[];window.open=url=>testDownloads.push(url)}');click_control(page,'#exportPackage');assert page.evaluate('window.testDownloads')==['https://github.com/jimjury/FluxScope-Hub/archive/refs/heads/main.zip'];page.evaluate('window.open=window.testOpen;delete window.testOpen;delete window.testDownloads')
            page.select_option('#taskProfile','soh');page.wait_for_function('window.sohProfile?.state.task!=null');assert page.locator('#warmupCurve').count()==0
            assert page.evaluate('S.points.length')==41;assert page.evaluate('INDEX_AXIS.value(S.points.at(-1))')==40
            for id in ['mainPredLegend','mainTruthLegend']:
                page.locator('#'+id).click();expect(page.locator('#'+id)).to_have_attribute('aria-pressed','false');page.locator('#'+id).click()
            checks.append('SOC default, shared UI and zero-based complete display')
            page.locator('#startBtn').click();page.wait_for_function('sohProfile.state.job&&!sohProfile.state.active');assert page.evaluate('sohProfile.state.received.length')==9
            info=page.evaluate("api('/api/run?id='+S.run)");assert info['summary']['processed']==9 and list(info['summary']['group_metrics'])==['1'];assert info['experiment_context']['format']==PACKET['format']
            assert all(abs(p['prediction']-80)<1e-4 for p in info['points']);first_run=info['id'];checks.append('real single group worker + independent known prediction')
            # Pause, cancelled stop and explicit stop through the actual controls.
            page.locator('#mobileSpeed').select_option('1');page.locator('#startBtn').click();page.wait_for_function('sohProfile.state.active&&sohProfile.state.received.length>0')
            page.locator('#pauseBtn').click();page.wait_for_function('sohProfile.state.paused');before=page.evaluate('sohProfile.state.received.length');page.wait_for_timeout(300);assert page.evaluate('sohProfile.state.received.length')<=before+1
            page.locator('#stopBtn').click();page.locator('#endRunDialog button[value="cancel"]').click();assert page.evaluate('sohProfile.state.active&&sohProfile.state.paused')
            page.locator('#stopBtn').click();page.locator('#endRunDialog button[value="end"]').click();page.wait_for_function('!sohProfile.state.active');assert page.locator('#transportTitle').inner_text()=='已结束';checks.append('pause / cancel stop / stop / explicit rerun')
            page.locator('#mobileSpeed').select_option('3');page.select_option('#sohMode','multi')
            # Empty selection cannot execute. Restore a non-contiguous subset.
            page.locator('#sohSubset input').evaluate_all('(nodes)=>nodes.forEach(n=>{n.checked=false;n.dispatchEvent(new Event("change"))})');expect(page.locator('#startBtn')).to_be_disabled()
            page.locator('#sohSubset input[value="2"]').check();page.locator('#sohSubset input[value="7"]').check();page.locator('#startBtn').click();page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===18')
            assert page.evaluate('[...sohProfile.state.results.keys()]')==['2','7'];assert page.evaluate("document.querySelectorAll('#sohGrid article').length")==2
            checks.append('empty scope rejected; non-contiguous groups restrict actual inference')
            # History must reconstruct complete display without running a worker.
            click_control(page,'.nav[data-tab="history"]');page.wait_for_selector('[data-load-run="'+first_run+'"]');page.locator('[data-load-run="'+first_run+'"]').click();page.wait_for_function('(id)=>S.run===id&&S.points.length===41',arg=first_run)
            assert page.evaluate('sohProfile.state.received.length')==9;checks.append('history restores full display with original keys without new inference')
            expect(page.locator('#weightSelect option:checked')).to_have_text(CATALOG['weights'][0]['name'])
            assert page.evaluate('sohProfile.state.canRun') is True,'registered native/browser resources stay executable after history restore'
            # Actual SD button, model validation, persistence, result ZIP and explicit remount.
            click_control(page,'#sdOpen');expect(page.locator('#sdLoad')).to_be_enabled();page.locator('#sdEject').click();expect(page.locator('#sdRefresh')).to_be_disabled();mounts=state['mounts'];page.locator('#sdClose').click();click_control(page,'#sdOpen');assert state['mounts']==mounts
            page.locator('#sdRemount').click();expect(page.locator('#sdLoad')).to_be_enabled();page.locator('#sdLoad').click();expect(page.locator('#sdDialog')).not_to_be_visible(timeout=30000)
            assert page.evaluate("sohProfile.state.weight.source.kind")=="sd";page.locator('#startBtn').click();page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9')
            page.locator('#openResults').click();page.locator('#sdSaveResult').click();expect(page.locator('#sdSaved')).to_contain_text('run-123-abcdef12.zip',timeout=30000)
            written=state['writes'][-1];assert len(written['rows'])==9 and {r['group'] for r in written['rows']}=={'1'};assert written['metadata']['experiment_context']['format']==PACKET['format'];assert written['summary']['MAPE'] is not None
            page.locator('#sdClose').click();page.locator('#closeResults').click();checks.append('SD JSON/model import, eject/remount and complete result ZIP')
            page.screenshot(path=str(OUT/'desktop.png'))
            for width,height in [(320,740),(375,812),(390,844),(680,900),(768,900),(1024,640),(1440,900)]:
                page.set_viewport_size({'width':width,'height':height})
                # WebKit can acknowledge the viewport before resize/ResizeObserver
                # returns the original controls. Wait for that state, not a fixed sleep.
                page.wait_for_function("""width=>{
                    const mobile=width<=950,bar=document.getElementById('transport');
                    return innerWidth===width&&document.body.classList.contains('mobile-layout')===mobile&&
                        (mobile?bar.parentElement===document.body:
                        document.querySelector('.chart-card').contains(bar)&&
                        document.querySelector('.metric-grid').closest('.readout-card')!==null);
                }""",arg=width,timeout=3000)
                page.evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                geometry.append(page.evaluate("""()=>{const rect=s=>{const r=document.querySelector(s).getBoundingClientRect();return {top:r.top,bottom:r.bottom,width:r.width,height:r.height}};return {width:innerWidth,height:innerHeight,mobile:document.body.classList.contains('mobile-layout'),chart:rect('.chart-card'),transport:rect('#transport'),inputs:rect('.inputs-card')}}"""))
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,'overflow')
                if width>950:
                    assert page.evaluate("(()=>{const plot=document.querySelector('.chart-card').getBoundingClientRect(),bar=document.getElementById('transport').getBoundingClientRect(),input=document.querySelector('.inputs-card').getBoundingClientRect();return bar.bottom<=plot.bottom&&input.top>=plot.bottom-1&&document.querySelector('.metric-grid').closest('.readout-card')!==null})()"),(width,'chart transport, input and readout organization')
                    if width>=1280 and height>=800:assert page.evaluate("['.readout-card','.inputs-card','.metric-grid'].every(s=>document.querySelector(s).getBoundingClientRect().bottom<=innerHeight+1)"),(width,'desktop same-screen')
            page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(OUT/'mobile.png'));checks.append('seven widths, desktop same-screen and mobile geometry')
            page.goto(base);reveal_control(page,'#taskProfile');page.wait_for_selector('#taskProfile');assert page.locator('#taskProfile').input_value()=='soc';checks.append('fresh entry remains SOC after SOH use')
            assert not errors,errors;browser.close()
    finally:
        server.shutdown();(OUT/'report.json').write_text(json.dumps({'checks':checks,'errors':errors,'geometry':geometry},ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS:',len(checks),'SOH behavior chains; explicitly synthetic model/data and SD API')


if __name__=='__main__':main()
