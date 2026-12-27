"""Real project HTTP/SQLite with browser controls. Numerical worker spawning is mocked explicitly."""
import http.client,json,os,sys,time
from pathlib import Path
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'runtime'),str(ROOT/'tools')]
from test_project_api import ProjectAPI
import soh_workspace_browser as host

def main():
    fixture=ProjectAPI('test_sdk_real_http_registers_frozen_runs_and_rejects_id_reuse');fixture.setUp();errors=[]
    pid=fixture.pid;doc=fixture.owner.project(pid);selected=fixture.owner._request(fixture.base+'/selection',fixture.body)
    doc.update(models=[selected['model']],assets=selected['assets'],plans=[{'id':'p1','revision':1,'name':'服务后台方案','profile':'soc','request':fixture.body,'weights':['w'],'datasets':['d'],'pairing':'all'}]);fixture.owner._request(fixture.base,{'revision':doc['revision'],'document':doc})
    grant,operator=fixture.member('execute');viewer_grant,viewer=fixture.member('view')
    class Handler(host.Handler):
        def project(self):
            u=urlsplit(self.path)
            if not u.path.startswith('/api/projects'):return False
            data=self.rfile.read(int(self.headers.get('Content-Length',0))) if self.command=='POST' else None
            headers={k:v for k,v in self.headers.items() if k.lower() in ('authorization','content-type')}
            con=http.client.HTTPConnection('127.0.0.1',fixture.server.server_port,timeout=10);con.request(self.command,self.path,data,headers);r=con.getresponse();body=r.read();self.send(r.status,body,{'Content-Type':r.getheader('Content-Type','application/json')});con.close();return True
        def do_GET(self):
            if not self.project():return super().do_GET()
        def do_POST(self):
            if not self.project():return super().do_POST()
    front=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=front.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();page=browser.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
            try:
                page.goto(f'http://127.0.0.1:{front.server_port}/fluxscope/');page.wait_for_function('window.FluxProjectUI');page.locator('#experimentToolsOpen').click();page.locator('#toolTab-projects').click();page.select_option('#projectProvider','service');page.fill('#projectKey',grant['credential']);page.locator('#projectConnect').click();page.wait_for_function('document.getElementById("projectSelect").options.length===2');page.select_option('#projectSelect',pid);page.wait_for_function('FluxProjectUI.project?.plans.length===1')
                expect(page.locator('#projectCreate')).to_be_hidden();expect(page.locator('#projectAddCurrent')).to_be_hidden();expect(page.locator('#projectApply')).to_be_hidden()
                page.locator('[data-project-plan=p1]').check()
                # Drop only the already accepted response, then require the same ID.
                page.evaluate('''()=>{const before=window.fetch;let lose=true;window.fetch=async(...args)=>{const response=await before(...args);if(lose&&new URL(args[0],location.href).pathname.endsWith('/batches')&&args[1]?.method==='POST'){lose=false;window.acceptedBatch=await response.clone().json();throw new TypeError('synthetic lost reply');}return response;};}''')
                page.locator('#projectBatchSubmit').click();page.wait_for_function('document.getElementById("projectPending").textContent.length===32');page.wait_for_function('!document.getElementById("projectBatchSubmit").disabled');first=page.evaluate('window.acceptedBatch');assert len(fixture.owner._request(fixture.base+'/batches'))==1
                page.locator('#projectBatchSubmit').click();expect(page.locator('#projectMessage')).to_contain_text('原提交');assert len(fixture.owner._request(fixture.base+'/batches'))==1
                page.locator('#closeExperimentTools').click();assert operator.batch(pid,first['id'])['state']=='waiting';page.locator('#experimentToolsOpen').click();page.locator('#toolTab-projects').click();page.fill('#projectKey',grant['credential']);page.locator('#projectConnect').click();page.wait_for_function('document.getElementById("projectSelect").options.length===2');page.select_option('#projectSelect',pid);page.wait_for_function('document.getElementById("projectPending").textContent.length===32');page.locator('#projectRetryPending').click();page.wait_for_function('document.getElementById("projectPending").textContent===""');assert len(fixture.owner._request(fixture.base+'/batches'))==1
                page.locator('#projectBatches button').filter(has_text='暂停调度').click();page.wait_for_function('document.getElementById("projectBatches").textContent.includes("paused")');assert operator.batch(pid,first['id'])['state']=='paused';page.locator('#projectBatches button').filter(has_text='取消任务').click();page.wait_for_function('document.getElementById("projectBatches").textContent.includes("cancelled")')
                page.locator('#projectDisconnect').click();page.fill('#projectKey',viewer_grant['credential']);page.locator('#projectConnect').click();page.wait_for_function('document.getElementById("projectSelect").options.length===2');page.select_option('#projectSelect',pid);page.wait_for_function('FluxProjectUI.project!=null');expect(page.locator('#projectBatchSubmit')).to_be_disabled();expect(page.locator('#projectGrant')).to_be_disabled();assert page.locator('#projectKey').input_value()==''
                assert not errors,errors
            except Exception:
                print(page.evaluate('({project:document.getElementById("projectMessage")?.textContent,pending:document.getElementById("projectPending")?.textContent})'));raise
            finally:browser.close()
    finally:front.shutdown();front.server_close();fixture.doCleanups()
    print('PASS real service UI: scoped credentials, lost accepted response, same-ID retry after close/reconnect, original batch controls with leases, view-only restrictions; numerical worker not used')
if __name__=='__main__':main()
