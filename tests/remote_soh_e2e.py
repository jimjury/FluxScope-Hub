"""Synthetic CNN through real authorized cloud HTTP, native worker and shared UI."""
import os,sys,json,shutil,subprocess,time,socket,tempfile,threading,urllib.request
from pathlib import Path
from browser_navigation import wait_for_saved_run
ROOT=Path(__file__).resolve().parents[1]


def wait_received(page,count=18,timeout=15):
    # Read through Playwright's inspector, without an in-page eval polling loop.
    # The gateway deliberately disallows unsafe-eval; do not relax its CSP for tests.
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if page.evaluate('(count)=>window.sohProfile?.state?.received?.length===count',count):return
        page.wait_for_timeout(100)
    raise AssertionError('saved experiment did not restore the expected original inference points')


def serve(stage):
    sys.path[:0]=[str(stage/'tools'),str(stage/'cloud')]
    from share_vm import ReadServer,index
    from remote_compute import RemoteCompute
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    os.environ['HUB_INFERENCE_PORT']=str(port)
    logfile=(stage/'native.log').open('w',encoding='utf-8')
    native=subprocess.Popen([sys.executable,'-B',str(stage/'runtime/main.py'),'serve','--no-browser','--port',str(port)],cwd=stage,stdout=logfile,stderr=logfile,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for _ in range(150):
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/bootstrap',timeout=1):break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('native service timeout')
        catalog,blobs=index(stage/'runtime');token=stage/'compute-token.txt';token.write_text('c'*48)
        server=ReadServer(('127.0.0.1',0),'r'*48,(catalog,blobs));server.compute=RemoteCompute(stage/'runtime',catalog,token)
        (stage/'ready.json').write_text(json.dumps({'port':server.server_port,'native_port':port}),encoding='utf-8')
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        while not (stage/'stop').exists():time.sleep(.1)
        server.shutdown()
    finally:native.terminate();native.wait(timeout=20);logfile.close()


def main():
    sys.path.insert(0,str(ROOT/'tests'));from soh_fixture import fixture
    from playwright.sync_api import sync_playwright,expect
    model,packet,catalog=fixture();out=ROOT/'reports/remote-soh';out.mkdir(parents=True,exist_ok=True)
    catalog['weights'][0]['name']='构造迁移实验 · SourceMaterial25 · Cell 5 → TargetMaterial45 · Cell 3 · 原始权重名称'
    with tempfile.TemporaryDirectory(prefix='fluxscope-soh-e2e-') as d:
        stage=Path(d)
        for folder in ['tools','cloud','web']:shutil.copytree(ROOT/folder,stage/folder,ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT/'runtime',stage/'runtime',ignore=shutil.ignore_patterns('library','runs','Archive','reports','__pycache__','publish','packages'))
        library=stage/'runtime/library';library.mkdir(exist_ok=True);(library/'model.flux.json').write_text(json.dumps(model,separators=(',',':')),encoding='utf-8');(library/'experiment.json').write_text(json.dumps(packet),encoding='utf-8')
        import hashlib
        catalog['weights'][0]['sha256']=hashlib.sha256((library/'model.flux.json').read_bytes()).hexdigest()
        (stage/'runtime/config').mkdir(exist_ok=True);(stage/'runtime/config/catalog.json').write_text(json.dumps(catalog),encoding='utf-8')
        env=dict(os.environ,OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1');log=(stage/'gateway.log').open('w',encoding='utf-8');python=os.environ.get('FLUX_TEST_PYTHON',sys.executable)
        process=subprocess.Popen([python,'-B','-X','utf8',str(Path(__file__).resolve()),'--serve',str(stage)],cwd=stage,env=env,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));errors=[]
        try:
            for _ in range(200):
                if (stage/'ready.json').exists():break
                if process.poll() is not None:raise RuntimeError((stage/'gateway.log').read_text(encoding='utf-8'))
                time.sleep(.1)
            else:raise RuntimeError('gateway start timeout')
            ports=json.loads((stage/'ready.json').read_text());port=ports['port'];base=f'http://127.0.0.1:{port}'
            with sync_playwright() as pw:
                channel=os.environ.get('FLUX_TEST_BROWSER');browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch(**({'channel':channel} if channel and os.environ.get('FLUX_TEST_ENGINE','chromium')=='chromium' else {}));page=browser.new_page(viewport={'width':1440,'height':900});page.on('pageerror',lambda e:errors.append(e.stack or str(e)));page.on('dialog',lambda d:d.accept());page.goto(base+'/compute.html')
                page.select_option('#task-profile','soh');page.locator('#compute-token').fill('c'*48);page.locator('#connect-compute').click();page.wait_for_selector('#soh-scope input[value="19"]');expect(page.locator('#start')).to_be_enabled()
                page.locator('#soh-scope input[value="1"]').uncheck();page.locator('#soh-scope input[value="2"]').check();page.locator('#soh-scope input[value="7"]').check();page.locator('#start').click()
                wait_for_saved_run(page,origin=base,profile='soh',timeout=90000);assert 'profile=soh' in page.url
                wait_received(page)
                assert page.evaluate('()=>S.points.length')==41;assert page.evaluate('()=>[...sohProfile.state.results.keys()]')==['2','7'];expect(page.locator('#startBtn')).to_be_disabled()
                assert page.evaluate('()=>S.catalog.models.length')==0,'cloud viewing must not expose private models anonymously'
                expect(page.locator('#weightSelect option:checked')).to_have_text(catalog['weights'][0]['name'])
                expect(page.locator('#weightSelect')).to_have_attribute('title',catalog['weights'][0]['name'])
                assert page.evaluate('()=>S.catalog.weights.length')==0,'a display option must not register private weights'
                assert page.evaluate('()=>sohProfile.state.canRun') is False
                assert page.evaluate('()=>sohProfile.state.stats.mean>=0');page.screenshot(path=str(out/'cloud-complete.png'))
                for reload_attempt in range(2):
                    page.reload()
                    wait_received(page)
                    assert not errors,errors
                    expect(page.locator('#weightSelect option:checked')).to_have_text(catalog['weights'][0]['name'])
                    assert page.locator('#weightSelect option[data-run-context]').count()==1,'reload must not accumulate metadata options'
                assert page.evaluate('()=>S.points.length')==41
                assert len(list((stage/'runtime/runs').glob('RUN_*')))==1,'reloading saved result must never start inference'
                # Enter on a fresh mobile browser context through the actual
                # existing cloud job, not a desktop page resized after setup.
                remote_id=page.evaluate('S.run').removeprefix('RUN_remote_')
                mobile_context=browser.new_context(viewport={'width':375,'height':812},has_touch=True)
                mobile=mobile_context.new_page();mobile_csp=[];mobile.on('pageerror',lambda e:errors.append(str(e)));mobile.on('dialog',lambda d:d.accept())
                mobile.on('response',lambda r:mobile_csp.append(r.headers.get('content-security-policy','')) if '/fluxscope/' in r.url and 'text/html' in r.headers.get('content-type','') else None)
                mobile.goto(base+'/compute.html?job='+remote_id);mobile.locator('#compute-token').fill('c'*48);mobile.locator('#connect-compute').click();expect(mobile.locator('#resume')).to_be_enabled(timeout=30000);mobile.locator('#resume').click()
                wait_for_saved_run(mobile,origin=base,profile='soh',timeout=90000);wait_received(mobile,timeout=30)
                assert mobile_csp and all("script-src 'self'" in policy and "'unsafe-eval'" not in policy for policy in mobile_csp),'mobile cloud viewing must retain gateway CSP'
                mobile.locator('.mobile-head-actions button',has_text='参数').click()
                expect(mobile.locator('#weightSelect option:checked')).to_have_text(catalog['weights'][0]['name'])
                expect(mobile.locator('#weightSelect')).to_have_attribute('title',catalog['weights'][0]['name'])
                assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                expect(mobile.locator('#startBtn')).to_be_disabled();assert mobile.evaluate('S.catalog.weights.length')==0
                mobile.screenshot(path=str(out/'cloud-mobile-context.png'));mobile_context.close()
                assert len(list((stage/'runtime/runs').glob('RUN_*')))==1,'mobile result viewing must not start inference'
                page.select_option('#taskProfile','soc');page.locator('#workbenchLoading').wait_for(state='detached');assert page.locator('#taskProfile').input_value()=='soc';assert not errors,errors
                # Native UI: actual quality subprocess, transient HTTP failure and
                # a paused server worker surviving a full page reload.
                local=browser.new_page(viewport={'width':1440,'height':900});local.on('pageerror',lambda e:errors.append(str(e)));local.on('dialog',lambda d:d.accept());starts=[];local.on('request',lambda r:starts.append(r.url) if '/api/start' in r.url else None);fault={'left':2}
                def fail_reads(route):
                    if fault['left']:
                        fault['left']-=1;route.fulfill(status=503,content_type='application/json',body='{"error":"test temporary disconnect"}')
                    else:route.continue_()
                local.route('**/api/events?**',fail_reads);local.goto(f'http://127.0.0.1:{ports["native_port"]}/');local.wait_for_selector('#taskProfile');local.select_option('#taskProfile','soh');local.wait_for_function('window.sohProfile?.state.task!=null&&!!window.FluxExperimentTools');local.locator('#startBtn').click();local.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9',timeout=30000);assert len(starts)==1,'retry must never resubmit inference'
                local.locator('#experimentToolsOpen').click();local.locator('[data-tool-tab="quality"]').click();local.locator('#checkDataQuality').click();expect(local.locator('#qualityResult')).to_contain_text('9 行',timeout=30000);local.locator('#closeExperimentTools').click();local.locator('#speedRange').fill('2');local.locator('#speedRange').dispatch_event('input');local.locator('#experimentToolsOpen').click();local.locator('[data-tool-tab="plans"]').click();local.locator('#planName').fill('专业版后台恢复');local.locator('#savePlan').click();local.locator('#enqueuePlan').click();local.locator('[data-tool-tab="queue"]').click();local.locator('#queueStart').click();local.wait_for_function('FluxExperimentTools.state.jobs[0]?.run!=null');local.locator('#queuePause').click();local.wait_for_function('FluxExperimentTools.state.paused');run_id=local.evaluate('FluxExperimentTools.state.jobs[0].run');local.reload();local.wait_for_function('!!window.FluxExperimentTools&&window.sohProfile?.state.task!=null');assert local.evaluate('FluxExperimentTools.state.queue') is False
                local.locator('#experimentToolsOpen').click();local.locator('[data-tool-tab="queue"]').click();local.locator('#queueStart').click();local.wait_for_function('FluxExperimentTools.state.paused');assert local.evaluate('FluxExperimentTools.state.jobs[0].run')==run_id;assert len(starts)==2,'resume must query the same paused worker'
                local.locator('#queuePause').click();local.wait_for_function('FluxExperimentTools.state.jobs[0].status==="completed"',timeout=30000);assert len(starts)==2;assert len(list((stage/'runtime/runs').glob('RUN_*')))==3;local.screenshot(path=str(out/'native-queue-recovery.png'));assert not errors,errors;browser.close()
            (out/'report.json').write_text(json.dumps({'status':'PASS','synthetic':True,'groups':['2','7'],'actual_inference_points':18,'full_display_per_group':41,'cloud_jobs_after_reload':1,'errors':errors},indent=2),encoding='utf-8')
            print('PASS: real cloud HTTP / native CNN / group selection / verified context / immutable full result / reload / SOC isolation / native quality / transient disconnect / paused server queue recovery')
        finally:
            (stage/'stop').touch()
            try:process.wait(timeout=25)
            except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=10)
            log.close()
            if errors:(out/'errors.json').write_text(json.dumps(errors),encoding='utf-8')


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--serve':serve(Path(sys.argv[2]))
    else:main()
