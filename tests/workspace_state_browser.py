"""Regress shared PC/local and browser workspace state without model dependencies."""
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from functools import partial
import json
import os
import sys
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]

class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/'):
            value={'token':'fixture','catalog':{'models':[],'weights':[],'datasets':[]},'version':'test','root':'local','envs':[],'settings':{}} if self.path.startswith('/api/bootstrap') else {}
            self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(value).encode())
        else:super().do_GET()
    def log_message(self,*args):pass

def main():
    probe='--probe' in sys.argv
    results=[]
    (ROOT/'reports').mkdir(exist_ok=True)
    with sync_playwright() as pw:
        launch={'headless':True}
        if os.environ.get('CHROME_EXECUTABLE'):launch['executable_path']=os.environ['CHROME_EXECUTABLE']
        browser=pw.chromium.launch(**launch)
        for edition in ('web','site'):
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime'/edition)))
            Thread(target=server.serve_forever,daemon=True).start()
            page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            try:
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.wait_for_function("typeof S!=='undefined' && !!S.overviewZoom && !!$('warmupCurve').onclick")
                initial=page.locator('#chartWindow').input_value()
                page.evaluate('''() => {
                  S.catalog={models:[{id:'model',name:'Fixture',adapter:'builtin',architecture:'GRU',features:['V'],outputs:[{id:'SOC',label:'SOC',unit:'%',factor:1}]}],weights:[{id:'weight',model_id:'model',name:'Fixture',collection:'fixture',dataset:'fixture',temperature:'25',condition:'test',warmup:2}],datasets:[{id:'data',name:'Fixture',dataset:'fixture',kind:'normalized',temperature:'25',condition:'test',rows:3,columns:['V','SOC'],target:'SOC',target_factor:1}]};
                  S.view='normalized';refreshDatasetGroups('fixture');renderDatasets('data');
                  S.runModel=structuredClone(selectedModel());S.runOutputs=schema(S.runModel);S.runTargets={SOC:{column:'SOC',factor:1}};
                  S.requestWarmup=2;S.total=3;S.started=Date.now();S.latencyTotal=.3;S.min=.1;S.max=.1;
                  S.points=Array.from({length:3},(_,row)=>({row,time:row,prediction:90-row,truth:89-row,error:1,is_scored:true,inference_ms:.1,features:[row]}));
                  renderTargets(S.runOutputs);updateReadout();setStatus('paused');S.paused=true;
                  renderTargets(S.runOutputs);
                }''')
                paused=page.locator('#lcdState').inner_text()
                page.evaluate('''() => {
                  S.active=false;S.cursorRow=2;S.cursorPinned=true;
                  clearPrediction();draw();
                }''')
                cleared=page.evaluate("({warmup:S.requestWarmup??null,cursor:S.cursorRow,pinned:S.cursorPinned,total:S.total,index:$('lcdIndex').textContent,progress:$('progressText').textContent})")
                page.evaluate('''async () => {
                  window.savedApi=api;window.savedRequest=requestBody;window.savedPoll=poll;
                  api=async path=>{if(path==='/api/start')return {id:'local-test'};throw Error('Unexpected API: '+path)};
                  requestBody=()=>({warmup:0,targets:{},input_kind:'normalized',max_points:null});poll=()=>{};
                  S.paused=false;S.active=false;S.remoteSource={id:'old-remote'};S.remoteData=[];
                  const u=new URL(location.href);u.searchParams.set('run','RUN_remote_'+'a'.repeat(32));u.searchParams.set('keep','1');history.replaceState(null,'',u);
                  $('chartWindow').value='120';await start();
                }''')
                local=page.evaluate("({runLink:new URL(location.href).searchParams.get('run'),keep:new URL(location.href).searchParams.get('keep'),remote:S.remoteSource??null,range:$('chartWindow').value})")
                page.evaluate('''() => {api=savedApi;requestBody=savedRequest;poll=savedPoll;S.active=false;S.ending=false;lockControls(false);clearPrediction();}''')
                result={'edition':edition,'initial_range':initial,'paused_after_display_refresh':paused,'cleared':cleared,'new_local_run':local}
                results.append(result)
                if not probe:
                    assert initial=='all',result
                    assert paused=='已暂停',result
                    assert cleared=={'warmup':None,'cursor':None,'pinned':False,'total':0,'index':'—','progress':'0 / —'},result
                    assert local=={'runLink':None,'keep':'1','remote':None,'range':'all'},result
                    assert page.locator('#inputSignalNote').count()==1
                    assert page.locator('#inputSignalNote').inner_text()==page.evaluate('S.signalValueNote||""')
                    assert page.locator('#signalCount').inner_text()=='' and page.locator('#featureCharts .feature-chart').count()==1
                    page.evaluate('''() => {
                      S.runOutputs=schema(selectedModel());S.runOutputs[0].label='目标'+('LongTarget'.repeat(30));
                      renderTargets(S.runOutputs);$('lcdValue').textContent=displayNum(1e30);
                      $('lcdUnit').textContent='W / (kg · m² · s)';fitReadout();
                    }''')
                    assert page.locator('#readoutTitle').get_attribute('title') and page.locator('#readoutTitle').inner_text()=='当前预测'
                    # Long values and actual geometry at required widths, including 200% viewport equivalent.
                    for width in (320,375,680,768,1024,1440,720):
                        page.set_viewport_size({'width':width,'height':900})
                        page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
                        assert page.locator('.readout-card').evaluate('(el)=>el.scrollWidth<=el.clientWidth+1')
                        page.wait_for_function("$('lcdUnit').getBoundingClientRect().bottom <= $('lcdUnit').closest('.crystal').getBoundingClientRect().bottom+1")
                    page.set_viewport_size({'width':1440,'height':900})
                    page.screenshot(path=str(ROOT/'reports'/f'workspace_state_{edition}.png'))
                    page.locator('#themeToggle').click()
                    page.screenshot(path=str(ROOT/'reports'/f'workspace_state_{edition}_dark.png'))
                    assert not errors,errors
            finally:
                page.close();server.shutdown();server.server_close()
        browser.close()
    report={'status':'REPRODUCED' if probe else 'PASS','data':'explicit UI fixtures; no private assets or inference','results':results}
    (ROOT/'reports'/('workspace_state_before.json' if probe else 'workspace_state.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True))

if __name__=='__main__':main()
