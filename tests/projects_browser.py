"""Actual browser workers, project UI, exact capsules, labels and analysis. Synthetic model/data."""
import hashlib,json,os,sys,tempfile,time,zipfile
from pathlib import Path
from http.server import ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host
OUT=ROOT/'reports/projects-browser';OUT.mkdir(parents=True,exist_ok=True)

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),host.Handler);Thread(target=server.serve_forever,daemon=True).start();checks=[];errors=[]
    with sync_playwright() as pw,tempfile.TemporaryDirectory() as temp:
        browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
        try:
            base=f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh'
            page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/favicon.svg')
            page.evaluate('''async()=>{const db=await new Promise((resolve,reject)=>{const r=indexedDB.open('FluxScope-browser',2);r.onupgradeneeded=()=>{r.result.createObjectStore('runs',{keyPath:'id'});r.result.createObjectStore('resources',{keyPath:'id'});};r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});await new Promise((resolve,reject)=>{const t=db.transaction(['runs','resources'],'readwrite');t.objectStore('resources').put({id:'legacy-marker',assets:[],marker:'原始存储保留'});t.objectStore('runs').put({id:'RUN_before3',status:'completed',request:{model:{id:'legacy',name:'旧结果',features:['any'],outputs:[{id:'prediction',factor:1,unit:''}]}},runtime:{},summary:{processed:1},points:[{row:0,features:[1.2345678901234567],prediction:0,truth:null,error:null}]});t.oncomplete=resolve;t.onerror=()=>reject(t.error);});db.close();}''')
            page.goto(base);page.wait_for_function('window.FluxProjectUI&&window.FluxInstrumentUI&&window.sohProfile?.state.task')
            migration=page.evaluate('''async()=>{const db=await new Promise((resolve,reject)=>{const r=indexedDB.open('FluxScope-browser');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});const get=(s,k)=>new Promise((resolve,reject)=>{const r=db.transaction(s).objectStore(s).get(k);r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});const result={version:db.version,stores:[...db.objectStoreNames],resource:await get('resources','legacy-marker'),run:await get('runs','RUN_before3')};db.close();return result;}''')
            assert migration['version']==3 and set(migration['stores'])>={'runs','resources','projects'};assert migration['resource']['marker']=='原始存储保留';assert migration['run']['points'][0]['features'][0]==1.2345678901234567;checks.append('real IndexedDB2→3 migration preserves existing results, resource metadata and original numeric precision')
            mobile_context=browser.new_context(viewport={'width':375,'height':812},has_touch=True,accept_downloads=True)
            mobile=mobile_context.new_page();mobile.on('pageerror',lambda e:errors.append(str(e)));mobile.goto(base);mobile.wait_for_function('window.FluxProjectUI&&window.sohProfile?.state.task')
            mobile.locator('.mobile-head-actions button',has_text='更多').click();mobile.locator('#experimentToolsOpen').click();mobile.locator('#toolTab-projects').click()
            expect(mobile.locator('#projectTransferCancel')).to_be_disabled()
            long_name='Panasonic LG - temperature - condition - original experiment '+'arbitrary_feature_'*5
            mobile.fill('#projectName',long_name);mobile.locator('#projectCreate').click();mobile.wait_for_function('(n)=>FluxProjectUI.project?.name===n',arg=long_name)
            name_box=mobile.locator('#projectName').bounding_box();panel_box=mobile.locator('#projectPanel-projects').bounding_box();assert name_box['width']>=panel_box['width']*.9
            assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert mobile.locator('#projectPanel-projects').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            assert mobile.locator('#projectIdentity').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            mobile.screenshot(path=str(OUT/'project-mobile-first-375.png'))
            mobile.locator('#closeExperimentTools').click();mobile.locator('.mobile-head-actions button',has_text='更多').click();mobile.locator('#themeToggle').click()
            if mobile.locator('.mobile-sheet[open]').count():mobile.keyboard.press('Escape')
            mobile.locator('.mobile-head-actions button',has_text='更多').click();mobile.locator('#experimentToolsOpen').click();mobile.locator('#toolTab-projects').click()
            assert mobile.locator('#projectName').input_value()==long_name;mobile.screenshot(path=str(OUT/'project-mobile-theme-375.png'));mobile_context.close()
            checks.append('mobile-first More entry, actual IndexedDB creation/reopen, full-width long project name and theme rendering')
            assert not errors,errors
            page.locator('#startBtn').click();page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9')
            original_packet=page.evaluate('async()=>FluxWorkflowUI.resultPackage()');original_id=json.loads(original_packet['record_json'])['id'];original_file=Path(temp)/'original-result.json';original_file.write_text(json.dumps(original_packet,ensure_ascii=False),encoding='utf-8')
            page.locator('#experimentToolsOpen').click();page.locator('#toolTab-projects').click();page.fill('#projectName','构造验证项目 · 原资源保留');page.locator('#projectCreate').click();page.wait_for_function('FluxProjectUI.project?.revision===1')
            page.locator('#projectAddCurrent').click();page.wait_for_function('FluxProjectUI.project?.plans.length===1');assert page.evaluate('FluxProjectUI.project.assets.length')>=2
            project=page.evaluate('FluxProjectUI.project');assert len(project['models'])==1;assert all(a['sha256'] for a in project['assets']);checks.append('visible create + actual resource bytes and original declaration bound to a saved plan')
            page.locator('#toolTab-review').click();page.locator('#reviewCurrent').click();page.wait_for_function('document.getElementById("reviewOutput").options.length>1');page.select_option('#reviewSection','curves');page.locator('#reviewAnalyze').click();expect(page.locator('#reviewCanvas')).to_be_visible()
            page.fill('#reviewLayoutName','差分检查布局');page.locator('#reviewSaveLayout').click();page.wait_for_function('document.getElementById("reviewMessage").textContent.includes("布局已保存")')
            page.select_option('#reviewSection','health');page.fill('#healthRules',json.dumps({'format':'fluxscope.health.v1','fields':{host.MODEL['features'][0]:{'minimum':1e6}}}));page.locator('#healthCheck').click();expect(page.locator('#healthReport')).to_contain_text('below_range');page.locator('#healthSave').click();page.wait_for_function('document.getElementById("reviewMessage").textContent.includes("规则已保存")');checks.append('actual stored predictions plotted; explicit health rules flag known synthetic out-of-range values')
            page.select_option('#reviewSection','labels');page.fill('#labelCategory','人工核对');page.select_option('#labelReview','reviewed');page.fill('#labelTruth','0');page.locator('#labelSave').click();page.wait_for_function('document.getElementById("labelSelect").options.length===2')
            with page.expect_download() as dl:page.locator('#labelExport').click()
            candidates=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert candidates['training_started'] is False and candidates['candidates'][0]['annotation']['truth']==0;assert candidates['candidates'][0]['points'];checks.append('range + output + group scoped reviewed labels export original samples with separate human truth')
            page.select_option('#reviewSection','admission');
            with page.expect_download() as dl:page.locator('#reviewReferenceTemplate').click()
            reference=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert reference['context']['resources']['dataset'];assert all(v is None for p in reference['samples'] for v in p['outputs'].values());checks.append('reference template binds original data/scaler/execution and never manufactures expected predictions')
            # Independent known synthetic CNN prediction is 80 in original stored units.
            for point in reference['samples']:
                for output in point['outputs']:point['outputs'][output]=80
            f=Path(temp)/'reference.json';f.write_text(json.dumps(reference),encoding='utf-8')
            with page.expect_file_chooser() as chooser:page.locator('#reviewVerify').click()
            chooser.value.set_files(f);page.wait_for_function('document.getElementById("admissionResult").textContent.startsWith("passed")');checks.append('real CNN worker passes independent expected-output reference through visible file chooser')
            page.locator('#reviewLoadWorkbench').click();page.wait_for_function('!document.getElementById("experimentTools").open&&!S.active');assert page.evaluate('sohProfile.state.received.length')==9;page.locator('#experimentToolsOpen').click();checks.append('saved result loads through the visible original-workbench action without re-running the model')
            page.locator('#toolTab-projects').click();page.check('#projectAdmissionRequired');page.locator('#projectSavePolicy').click();page.wait_for_function('FluxProjectUI.project?.admission_required===true')
            with page.expect_download() as dl:page.locator('#projectExport').click()
            bundle=Path(temp)/'project.zip';dl.value.save_as(bundle)
            with zipfile.ZipFile(bundle) as archive:
                manifest=json.loads(archive.read('project.json'));assert len(manifest['assets'])>=2;assert set(manifest['configurations'])>={'label','layout','health','admission'}
                for a in manifest['assets']:
                    raw=b''.join(archive.read(c['entry']) for c in a['chunks']);assert len(raw)==a['bytes'] and hashlib.sha256(raw).hexdigest()==a['sha256']
            checks.append('complete selected project exports actual exact resource bytes plus plans, labels, rules, layouts and validation history')
            fresh=browser.new_context(accept_downloads=True);other=fresh.new_page();other.on('dialog',lambda d:d.accept());other.on('pageerror',lambda e:errors.append(str(e)));other.goto(base);other.wait_for_function('window.FluxProjectUI&&window.sohProfile?.state.task');other.locator('#experimentToolsOpen').click();other.locator('#toolTab-projects').click()
            with other.expect_file_chooser() as chooser:other.locator('#projectImport').click()
            chooser.value.set_files(bundle);other.wait_for_function('!document.getElementById("projectPreviewRestore").disabled');other.locator('#projectPreviewRestore').click();other.wait_for_function('FluxProjectUI.project?.import_sha256')
            assert other.evaluate('FluxProjectUI.project.documents.admission.every(v=>v.document.status==="pending")');assert other.evaluate('FluxProjectUI.project.documents.label.length')==1
            assert other.evaluate('FluxProjectUI.project.admission_required===true')
            other.select_option('#projectPlan',other.locator('#projectPlan option').nth(1).get_attribute('value'));other.locator('#projectApply').click();other.wait_for_function('S.projectRef!=null');expect(other.locator('#experimentMessage')).to_contain_text('已恢复');other.locator('#closeExperimentTools').click();other.locator('#startBtn').click();other.wait_for_function('''[...document.querySelectorAll('.connection-feedback,.toast,#experimentMessage,#projectMessage,#transportSubtitle')].some(n=>n.textContent.includes('参考验证'))''');assert other.evaluate('async()=>(await api("/api/history")).length')==0
            other.locator('#experimentToolsOpen').click();other.locator('#toolTab-projects').click();other.check('#projectValidationOnly');other.locator('#projectApply').click();other.wait_for_function('S.projectRef?.validation_only===true');other.locator('#closeExperimentTools').click();other.locator('#startBtn').click();other.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9');assert other.evaluate('async()=>((await api("/api/run?id="+S.run)).manifest.purpose)')=='reference_validation';checks.append('fresh browser restores atomically, keeps admission policy, blocks pending ordinary execution, and explicitly runs actual reference validation')
            other.locator('[data-tab=history]').first.click()
            with other.expect_file_chooser() as chooser:other.locator('#importPortableResult').click()
            chooser.value.set_files(original_file);other.wait_for_function('(id)=>S.run===id',arg=original_id);other.locator('#experimentToolsOpen').click();other.locator('#toolTab-review').click();other.locator('#reviewCurrent').click();other.wait_for_function('document.getElementById("reviewOutput").options.length>1');other.select_option('#reviewSection','labels');other.locator('#labelRefresh').click();other.wait_for_function('document.getElementById("labelSelect").options.length===2')
            with other.expect_download() as dl:other.locator('#labelExport').click()
            restored_labels=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert restored_labels['candidates'][0]['points']==candidates['candidates'][0]['points'];fresh.close();checks.append('labels and saved source identity remain linked after independent result import without trusting imported results for model admission')
            for width in [320,375,680,768,1024,1440,720]:
                page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(50)
                for tab in ['projects','review']:
                    page.locator('#toolTab-'+tab).click();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
                    for selector in ['#experimentTools','#projectPanel-'+tab]:assert page.locator(selector).evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(width,selector)
                    for node in page.locator('#projectPanel-'+tab+' button:visible').all():
                        rect=node.bounding_box();assert rect['height']>=44,(width,node.inner_text(),rect)
                    if width in (320,375,1440,720):page.screenshot(path=str(OUT/('project-'+tab+'-'+str(width)+'.png')))
            page.screenshot(path=str(OUT/'project-mobile.png'));checks.append('six actual viewport widths plus 200-percent equivalent; complete controls and no horizontal overflow')
            assert not errors,errors
        except Exception:
            print(page.evaluate('({project:document.getElementById("projectMessage")?.textContent,review:document.getElementById("reviewMessage")?.textContent,experiment:document.getElementById("experimentMessage")?.textContent})'))
            print(page.evaluate('''()=>{const p=document.querySelector('[data-tool-panel=projects]'),b=p.getBoundingClientRect();return {width:p.clientWidth,scroll:p.scrollWidth,bounds:{left:b.left,right:b.right},outside:[...p.querySelectorAll('*')].filter(n=>{const r=n.getBoundingClientRect();return r.width&&r.right>b.right+1}).slice(0,20).map(n=>({id:n.id,tag:n.tagName,text:n.textContent.slice(0,80),width:n.clientWidth,scroll:n.scrollWidth,right:n.getBoundingClientRect().right}))}}'''))
            for context in browser.contexts:
                for item in context.pages:
                    if item is page:continue
                    print(item.evaluate('''async()=>({run:S.run,project_ref:S.projectRef,active:S.active,history:(await api('/api/history')).map(r=>({id:r.id,status:r.status})),body:document.body.innerText.slice(-2200)})'''))
            page.screenshot(path=str(OUT/'failure.png'));raise
        finally:
            (OUT/'report.json').write_text(json.dumps({'checks':checks,'errors':errors,'device':'not used; synthetic data, real browser workers'},ensure_ascii=False,indent=2),encoding='utf-8');browser.close();server.shutdown()
    print('PASS project UI:',len(checks))
if __name__=='__main__':main()
