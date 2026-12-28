"""Generated data, actual workers and visible workflow controls; device UART is a named HTTP simulation."""
import json,hashlib,sys,os,tempfile,time
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host
OUT=ROOT/'reports/workflow-browser';OUT.mkdir(parents=True,exist_ok=True)
live={'active':False,'stop':0}
class Handler(host.Handler):
    def do_POST(self):
        if urlsplit(self.path).path=='/api/live/session':
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if body['action']=='start':live['active']=True;return self.send(200,{'session_id':'synthetic-uart','first_seq':0})
            live['active']=False;live['stop']+=1;return self.send(200,{'stopping':True})
        return super().do_POST()
    def do_GET(self):
        u=urlsplit(self.path)
        if u.path=='/api/live/samples':
            after=int(parse_qs(u.query)['after'][0]);rows=[{'seq':i,'line':','.join(str((i+j)/20) for j in range(4))} for i in range(after,min(after+4,12))]
            return self.send(200,{'session_id':'synthetic-uart','lines':rows,'next':rows[-1]['seq']+1 if rows else after,'active':live['active'],'error':''})
        return super().do_GET()

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start();checks=[];errors=[]
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();page=browser.new_page(accept_downloads=True);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
        try:
            page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh');page.wait_for_function('window.sohProfile?.state.task&&window.FluxWorkflowUI&&document.getElementById("liveStart")')
            # Independently computed core contract expectations, including bad frames.
            result=page.evaluate('''()=>{const W=FluxWorkflow,out=[];const p=new W.Frames(['pressure','speed']);out.push(p.push('1,2\\n3,4\\n').map(f=>f.values));for(const text of ['{"seq":9007199254740992,"values":{"x":1}}\\n','{"values":{"x":null}}\\n']){try{new W.Frames(['x']).push(text);out.push(false)}catch{out.push(true)}}const gap=new W.Frames(['x']);gap.push('{"seq":"100","values":{"x":1}}\\n');try{gap.push('{"seq":"102","values":{"x":2}}\\n');out.push(false)}catch{out.push(true)}out.push(W.eta(10,100,10000));return out}''')
            assert result[0]==[{'pressure':1,'speed':2},{'pressure':3,'speed':4}] and result[1:4]==[True]*3 and result[4]=={'min':72,'max':113},result
            checks.append('generic feature names; finite values; unsafe integer and sequence-gap rejection; independent ETA bounds')
            page.evaluate('()=>{const before=window.fetch;window.workflowNative=before;window.singleSubmits=0;let lose=true;window.fetch=async(...args)=>{const response=await before(...args);if(String(args[0])==="/api/start"){window.singleSubmits++;if(lose){lose=false;window.singleAccepted=(await response.clone().json()).id;throw new TypeError("synthetic lost response")}}return response}}')
            click_control(page,'#startBtn');page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===9')
            assert page.evaluate('S.run===window.singleAccepted&&window.singleSubmits===1&&!FluxSubmission.hasPending()');page.evaluate('()=>{window.fetch=window.workflowNative;}')
            checks.append('single-run lost response resolves the same actual worker using its persistent receipt, with one submission')
            original=page.evaluate('S.run');click_control(page,'[data-tab=history]')
            assert page.evaluate('''async()=>{const first=await FluxSD.hashBlob(await FluxSDBridge.exportResult(S.run));await new Promise(r=>setTimeout(r,30));return first===await FluxSD.hashBlob(await FluxSDBridge.exportResult(S.run));}'''),'Repeated unchanged SD export must keep the same save identity'
            with page.expect_download() as dl:page.locator('#exportPortableResult').click()
            packet=json.loads(Path(dl.value.path()).read_text(encoding='utf-8'));assert hashlib.sha256(packet['record_json'].encode()).hexdigest()==packet['sha256'];record=json.loads(packet['record_json'])
            assert len(record['points'])==9 and record['manifest']['resources'] and record['experiment_context']['format']=='fluxscope.experiment.v1'
            assert not any(k in record['request'] for k in ('python','trusted_model','weight_path','data_path'))
            portable=Path(tmp)/'record.json';portable.write_text(json.dumps(packet,ensure_ascii=False),encoding='utf-8')
            with page.expect_download() as dl:page.locator('#exportOfflineReport').click()
            html=Path(tmp)/'report.html';dl.value.save_as(html)
            offline=browser.new_context(offline=True);report=offline.new_page();report.goto(html.as_uri());expect(report.locator('#scope')).to_contain_text('9 个保存样本');expect(report.locator('#plotStatus')).to_contain_text('41 个原始坐标');assert report.locator('#chart').evaluate('c=>c.getContext("2d").getImageData(0,0,c.width,c.height).data.some(v=>v!==0)');offline.close()
            checks.append('actual inference result exact JSON SHA; explicit export strips execution paths; standalone HTML works with networking disabled')
            # A separate browser storage origin imports the archive into the original workbench.
            fresh=browser.new_context(accept_downloads=True);other=fresh.new_page();other.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh');other.wait_for_selector('#importPortableResult',state='attached');click_control(other,'[data-tab=history]')
            with other.expect_file_chooser() as chooser:other.locator('#importPortableResult').click()
            chooser.value.set_files(portable);other.wait_for_function('(id)=>S.run===id&&sohProfile.state.received?.length===9',arg=original)
            assert other.evaluate('sohProfile.state.received[0].sample_key')==record['points'][0]['sample_key'];fresh.close();checks.append('portable result reopens through visible file chooser with original sparse sample keys and full experiment domain')
            click_control(page,'[data-tab=studio]')
            page.evaluate('()=>{const before=window.fetch;let lose=true;window.fetch=async(...args)=>{if(String(args[0]).startsWith("/api/submission"))throw new TypeError("synthetic query unavailable");const response=await before(...args);if(lose&&String(args[0])==="/api/start"){lose=false;window.unconfirmedRun=(await response.clone().json()).id;throw new TypeError("synthetic lost response")}return response}}')
            click_control(page,'#startBtn');page.wait_for_function('!sohProfile.state.active&&FluxSubmission.hasPending()');unconfirmed=page.evaluate('window.unconfirmedRun')
            # Explicitly await HTTP evaluation; WebKit's predicate polling can
            # otherwise treat a pending Promise as truthy before it resolves.
            deadline=time.monotonic()+10
            while page.evaluate('async id=>(await api("/api/run?id="+id)).status',unconfirmed)!='completed':
                assert time.monotonic()<deadline,'worker did not finish';page.wait_for_timeout(40)
            page.reload();page.wait_for_function('window.sohProfile?.state.task&&document.getElementById("queryPendingSubmission")');click_control(page,'[data-tab=history]');page.locator('#queryPendingSubmission').click();page.wait_for_function('(id)=>S.run===id&&sohProfile.state.received?.length===9&&!FluxSubmission.hasPending()',arg=unconfirmed)
            assert len(page.evaluate('async()=>api("/api/history")'))==2;checks.append('unknown single submission survives reload; visible query restores the original archive without starting another model')
            click_control(page,'#experimentToolsOpen');page.locator('#toolTab-live').click();page.select_option('#liveSource','device');page.select_option('#livePin','4');page.locator('#liveStart').click();page.wait_for_function('S.live&&S.points.length===12');assert page.evaluate('S.points.every(p=>p.truth===null&&p.is_scored===false&&Number.isFinite(p.prediction))');expect(page.locator('#weightSelect')).to_be_disabled();expect(page.locator('#rmseValue')).to_have_text('—');expect(page.locator('#sohMape')).to_have_text('—')
            page.locator('#liveStop').click();page.wait_for_function('!S.active&&S.liveRecord?.points.length===12');assert live['stop']==1;assert page.evaluate('S.summary.RMSE===null&&S.summary.scored===0')
            page.locator('#closeExperimentTools').click()
            with page.expect_download() as dl:page.locator('#sohExport').click()
            sidebar=json.loads(json.loads(Path(dl.value.path()).read_text())['record_json']);assert sidebar['id']==page.evaluate('S.run') and len(sidebar['points'])==12
            checks.append('explicitly simulated ESP32 UART source feeds actual float32 SOHUDA worker; historical controls locked, scores blank, sidebar export uses the actual live archive')
            click_control(page,'[data-tab=history]')
            with page.expect_download() as dl:page.locator('#exportPortableResult').click()
            saved=json.loads(json.loads(Path(dl.value.path()).read_text())['record_json']);assert len(saved['points'])==12 and saved['runtime']['source']=='live'
            click_control(page,'#experimentToolsOpen');page.locator('#toolTab-live').click()
            for width in [320,375,680,768,1024,1440,720]:
                page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(70);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
                for selector in ['#experimentTools','#workflowLivePanel']:
                    assert page.locator(selector).evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(width,selector)
                for selector in ['#liveStart','#liveStop','#liveFields','#liveSource']:
                    assert page.locator(selector).bounding_box()['height']>=44,(width,selector)
            page.screenshot(path=str(OUT/'live-controls.png'));checks.append('live controls and generic names fit 320/375/680/768/1024/1440 widths and 200-percent viewport equivalent')
            assert not errors,errors
        except Exception:
            print(page.evaluate('async()=>({run:S.run,job:sohProfile.state.job,ready:sohProfile.state.workspaceReady,received:sohProfile.state.received?.length,reference:sohProfile.state.reference,token:sohProfile.state.token,history:(await api("/api/history")).map(r=>({id:r.id,status:r.status})),pending:FluxSubmission.hasPending(),notices:[...document.querySelectorAll("#experimentMessage,.toast,.error-text")].map(e=>e.textContent)})'))
            print(page.evaluate('({message:document.getElementById("liveMessage")?.textContent,active:S.active,live:S.live,points:S.points.length,fields:document.getElementById("liveFields")?.value,errors:[...document.querySelectorAll(".toast,.error-text")].map(n=>n.textContent)})'))
            page.screenshot(path=str(OUT/'failure.png'));raise
        finally:
            (OUT/'report.json').write_text(json.dumps({'checks':checks,'errors':errors,'device':'simulated UART API; real browser workers'},ensure_ascii=False,indent=2),encoding='utf-8');browser.close();server.shutdown()
    print('PASS workflow behavior chains:',len(checks))
if __name__=='__main__':main()
