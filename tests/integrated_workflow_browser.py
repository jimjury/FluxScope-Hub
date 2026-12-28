"""Visible batch/plan/storage flows; generated resources and actual float32 workers."""
import base64,copy,hashlib,io,json,os,struct,sys,tempfile,zipfile
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host
BASE=json.loads((ROOT/'runtime/site/demo/model.flux.json').read_text(encoding='utf-8-sig'))
MODELS={};CAT={'models':[],'weights':[],'datasets':[],'version':'fixture'};FILES={}
for n,bias in [(1,.5),(2,.25)]:
    m=copy.deepcopy(BASE);m['features']=m['features'][:n]
    p=m['tensors']['proj.0.weight'];p['data']=base64.b64encode(base64.b64decode(p['data'])[:4*n]).decode();p['shape']=[1,n]
    m['tensors']['head.3.weight']['data']=base64.b64encode(struct.pack('<f',0)).decode();m['tensors']['head.3.bias']['data']=base64.b64encode(struct.pack('<f',bias)).decode()
    path=f'library/variant{n}.flux.json';FILES[path]=json.dumps(m).encode();MODELS[n]=m
    CAT['models'].append({'id':f'm{n}','name':f'构造GRU · {n}输入','adapter':'builtin','architecture':'GRU','features':m['features'],'outputs':m['outputs']})
    CAT['weights'].append({'id':f'w{n}','name':f'构造权重 · {n}输入','path':path,'model_id':f'm{n}','collection':'构造输入对比','dataset':'构造数据','temperature':'25','condition':'测试','warmup':0})
for n,rows in [(1,32),(2,40)]:
    path=f'library/data{n}.csv';FILES[path]=('特征 A,特征 B,target\n'+''.join(f'{i/50},{i/100},0.4\n' for i in range(rows))).encode()
    CAT['datasets'].append({'id':f'd{n}','name':f'构造数据{n}','path':path,'dataset':'构造数据','temperature':'25','condition':'测试','kind':'normalized','rows':rows,'columns':['特征 A','特征 B','target'],'target':'target','target_factor':1})
class Handler(host.Handler):
    def do_GET(self):
        path=urlsplit(self.path).path.removeprefix('/fluxscope/')
        if path=='catalog.json':return self.send(200,CAT)
        if path in FILES:return self.send(200,FILES[path])
        super().do_GET()

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();checks=[];errors=[]
    out=ROOT/'reports/integrated-workflow';out.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as pw,tempfile.TemporaryDirectory() as tmp:
            engine=os.environ.get('FLUX_TEST_ENGINE','chromium');browser=getattr(pw,engine).launch();context=browser.new_context(accept_downloads=True);page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
            url=f'http://127.0.0.1:{server.server_port}/fluxscope/';page.goto(url);page.wait_for_function('window.FluxExperimentTools&&S.catalog.weights.length===2&&document.getElementById("importPlan")')
            reveal_control(page,'#modelSelect').select_option('m2');reveal_control(page,'#weightSelect').select_option('w2');reveal_control(page,'#dataSelect').select_option('d1');page.locator('#openAdvanced').click();page.locator('#warmup').fill('0');page.select_option('#timeColumn','');page.locator('#closeAdvanced').click();set_playback_speed(page,'6');page.locator('#speedRange').dispatch_event('input')
            click_control(page,'#experimentToolsOpen');page.locator('#toolTab-plans').click();page.locator('#planName').fill('不同输入与两份数据')
            for value in ['w1','w2']:page.locator('[data-plan-weight][value="'+value+'"]').check()
            for value in ['d1','d2']:page.locator('[data-plan-data][value="'+value+'"]').check()
            page.select_option('#planPairing','all');page.evaluate('()=>{window.prepareBefore=FluxWorkflowUI.prepare;FluxWorkflowUI.prepare=async body=>{await new Promise(r=>setTimeout(r,120));return prepareBefore(body);};}');page.locator('#savePlan').click();expect(page.locator('#enqueuePlan')).to_be_disabled();expect(page.locator('#planName')).to_be_disabled();page.wait_for_function('FluxExperimentTools.state.plans.length===1&&!FluxExperimentTools.state.planBusy');page.evaluate('()=>{FluxWorkflowUI.prepare=window.prepareBefore;}');plan=page.evaluate('FluxExperimentTools.state.plans[0]')
            with page.expect_download() as dl:page.locator('#exportPlan').click()
            packet=json.loads(Path(dl.value.path()).read_text());assert packet['plan']['pairing']=='all' and 'scaler_path' not in packet['plan']['request'];packet['plan']['name']='重新导入的方案';packet['plan']['request']['python']='must-not-execute';plan_file=Path(tmp)/'plan.json';plan_file.write_text(json.dumps(packet,ensure_ascii=False),encoding='utf-8')
            with page.expect_file_chooser() as chooser:page.locator('#importPlan').click()
            chooser.value.set_files(plan_file);page.wait_for_function('FluxExperimentTools.state.plans.length===2');assert 'python' not in page.evaluate('FluxExperimentTools.state.plans[1].request');checks.append('visible plan export/import preserves pairing and strips executable/private paths')
            page.select_option('#savedPlan',plan['id']);page.locator('#enqueuePlan').click();page.wait_for_function('FluxExperimentTools.state.jobs.length===4');assert all(j['resource_name'] for j in page.evaluate('FluxExperimentTools.state.jobs'))
            page.locator('#toolTab-queue').click();page.locator('#queueStart').click();page.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs.every(j=>j.status==="completed")',timeout=30000)
            records=page.evaluate('async()=>Promise.all(FluxExperimentTools.state.jobs.map(j=>api("/api/run?id="+j.run)))');assert len(records)==4
            for rec in records:
                dims=int(rec['request']['weight_id'][1:]);count=32 if rec['request']['dataset_id']=='d1' else 40
                assert len(rec['points'])==rec['summary']['processed']==count and all(len(p['features'])==dims and p['prediction']==(.5 if dims==1 else .25) for p in rec['points'])
                assert rec['manifest']['plan']['id']==plan['id'] and len(rec['manifest']['resources'])==3;assert rec['manifest']['engine']['kernels'][0]['sha256']==hashlib.sha256((ROOT/'runtime/site/gru-worker.js').read_bytes()).hexdigest()
            checks.append('four actual worker runs: one/two generic inputs × two datasets; exact .5/.25 outputs, counts, frozen bindings and provenance')
            # A resource change is rejected before any new queue item is committed.
            page.locator('#toolTab-plans').click();page.select_option('#savedPlan',plan['id']);before=page.evaluate('FluxExperimentTools.state.jobs.length');old=FILES['library/variant1.flux.json'];FILES['library/variant1.flux.json']=old+b' '
            page.locator('#enqueuePlan').click();expect(page.locator('#experimentMessage')).to_contain_text('资源内容已变化');assert page.evaluate('FluxExperimentTools.state.jobs.length')==before;FILES['library/variant1.flux.json']=old
            checks.append('changed weight bytes reject the whole enqueue operation without partial jobs')
            # Real second tab changes stored plans; stale tab must retain its draft.
            other=context.new_page();other.on('dialog',lambda d:d.accept());other.goto(url);other.wait_for_function('!!window.FluxExperimentTools&&document.getElementById("importPlan")');click_control(other,'#experimentToolsOpen');other.locator('#toolTab-plans').click();other.locator('#planName').fill('另一标签保存');other.locator('#savePlan').click();other.wait_for_function('FluxExperimentTools.state.plans.length===3');expect(page.locator('#toolStorageConflict')).to_be_visible()
            page.locator('#planName').fill('不能覆盖旧草稿');page.locator('#savePlan').click();expect(page.locator('#experimentMessage')).to_contain_text('其他页面');assert other.evaluate('FluxExperimentTools.state.plans.length')==3
            page.get_by_role('button',name='采用已保存工具配置',exact=True).click();page.wait_for_function('FluxExperimentTools.state.storage&&FluxExperimentTools.state.plans.length===3');checks.append('actual two-tab storage conflict preserves newer content and offers explicit adoption')
            other.close();page.locator('#closeExperimentTools').click()
            # SD result ZIP uses the same archive contract, with exact checksummed record.
            click_control(page,'[data-tab=history]');page.locator('[data-load-run="'+records[0]['id']+'"]').click();page.wait_for_function('(id)=>S.run===id',arg=records[0]['id']);packet=page.evaluate('FluxWorkflowUI.resultPackage()');bundle=Path(tmp)/'sd-result.zip'
            with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_STORED) as z:z.writestr('record.json',json.dumps(packet,ensure_ascii=False))
            fresh=browser.new_context();import_page=fresh.new_page();import_page.goto(url);import_page.wait_for_selector('#importPortableResult',state='attached');click_control(import_page,'[data-tab=history]')
            with import_page.expect_file_chooser() as chooser:import_page.locator('#importPortableResult').click()
            chooser.value.set_files(bundle);import_page.wait_for_function('(id)=>S.run===id&&S.points.length===32',arg=records[0]['id']);checks.append('SD-format stored ZIP roundtrip reopens original samples without running a model');fresh.close()
            # Paused and offline time cannot turn into a false ETA.
            result=page.evaluate('''()=>{const c=new FluxWorkflow.ProgressClock(),r=[];r.push(c.observe('a',0,100,'running',0));r.push(c.observe('a',10,100,'running',10000));r.push(c.observe('a',10,100,'paused',11000));r.push(c.observe('a',10,100,'running',900000));r.push(c.observe('a',20,100,'running',910000));r.push(c.observe('a',20,100,'offline',920000));r.push(c.observe('a',20,100,'running',990000));return r;}''');assert result==[None,{'min':72,'max':113},None,None,{'min':64,'max':100},None,None],result
            checks.append('independent clock verifies pause/offline exclusion and reset before ETA resumes')
            # Actual IndexedDB boundary: a named quota fault retains memory data,
            # reports unsaved state and blocks another computation until export.
            quota=browser.new_context(accept_downloads=True);qp=quota.new_page();qp.goto(url);qp.wait_for_function('window.FluxExperimentTools&&window.FluxWorkflowUI&&S.catalog.weights.length===2');set_playback_speed(qp,'6');qp.locator('#speedRange').dispatch_event('input')
            qp.evaluate('()=>{const put=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(value,...args){if(this.name==="runs"&&value.status==="completed"&&value.points?.length)throw new DOMException("explicit quota fixture","QuotaExceededError");return put.call(this,value,...args);};}')
            click_control(qp,'#startBtn');qp.wait_for_function('!S.active&&S.summary?.processed===32');expect(qp.locator('#transportSubtitle')).to_contain_text('尚未保存');unsaved=qp.evaluate('S.run');click_control(qp,'[data-tab=history]')
            with qp.expect_download() as dl:qp.locator('#exportPortableResult').click()
            retained=json.loads(json.loads(Path(dl.value.path()).read_text())['record_json']);assert retained['id']==unsaved and len(retained['points'])==32
            click_control(qp,'[data-tab=studio]');click_control(qp,'#startBtn');qp.wait_for_function('!S.active&&!S.starting');assert len(qp.evaluate('async()=>api("/api/history")'))==1;quota.close();checks.append('explicit IndexedDB quota fault reports unsaved state, exports all 32 real worker samples and prevents another run')
            assert not errors,errors;page.screenshot(path=str(out/(engine+'.png')));browser.close()
        report={'engine':engine,'checks':checks,'data':'generated public models; actual workers; no physical serial device'};(out/(engine+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print('PASS integrated workflows:',len(checks),engine)
    finally:server.shutdown();server.server_close()
if __name__=='__main__':main()
