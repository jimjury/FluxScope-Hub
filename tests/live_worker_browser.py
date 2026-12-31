"""Actual float32 browser kernels: live/file parity, saved scaling and interruption boundaries."""
import json,os,sys,copy,base64,struct
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'));from soh_fixture import fixture

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(ROOT/'runtime/site')));Thread(target=server.serve_forever,daemon=True).start();checks=[]
    try:
        with sync_playwright() as pw:
            browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();page=browser.new_page();page.goto(f'http://127.0.0.1:{server.server_port}/favicon.svg')
            page.evaluate('''()=>{window.workerRun=(req,live,options={})=>new Promise((resolve,reject)=>{const worker=new Worker('/gru-worker.js'),points=[],errors=[],timer=setTimeout(()=>{worker.terminate();reject(Error('worker timeout'))},10000);worker.onmessage=e=>{const m=e.data;if(m.type==='points')points.push(...m.points);if(m.type==='error'){errors.push(m.error);if(!live){clearTimeout(timer);worker.terminate();resolve({points,errors})}}if(m.type==='summary'){clearTimeout(timer);worker.terminate();resolve({points,errors,summary:m.summary})}};worker.onerror=e=>{clearTimeout(timer);worker.terminate();reject(Error(e.message))};if(live){worker.postMessage({type:'live-start',request:req});const frames=req.data.map((values,i)=>({seq:String(i),values}));if(options.gap)frames[1].seq='3';if(options.overflow)frames.at(-1).values[req.model.features[0]]=1e300;worker.postMessage({type:'live-samples',frames});worker.postMessage({type:'live-stop'});}else worker.postMessage({type:'start',request:req});});}''')
            gru=json.loads((ROOT/'runtime/site/demo/model.flux.json').read_text(encoding='utf-8-sig'));soh=fixture()[0]
            multi=copy.deepcopy(gru);last=multi['tensors']['head.3.weight'];last['data']=base64.b64encode(base64.b64decode(last['data'])*2).decode();last['shape'][0]=2
            bias=multi['tensors']['head.3.bias'];original=struct.unpack('<f',base64.b64decode(bias['data']))[0];bias['data']=base64.b64encode(struct.pack('<ff',original,original+.125)).decode();bias['shape']=[2];multi['outputs']=[{'id':'first','label':'输出一','unit':'kN','factor':1},{'id':'second','label':'输出二','unit':'m/s','factor':2}]
            for label,model in [('GRU',gru),('multi-output GRU',multi),('SOHUDA',soh)]:
                data=[{f:(i+j+1)/37 for j,f in enumerate(model['features'])} for i in range(16)]
                req={'model':model,'data':data,'mapping':{},'input_kind':'normalized','warmup':3,'targets':{},'sample_interval':1,'speed':'max'}
                offline=page.evaluate('req=>workerRun(req,false)',req);live=page.evaluate('req=>workerRun(req,true)',req)
                assert not live['errors'] and not offline['errors'],(label,live,offline)
                assert len(live['points'])==len(offline['points'])==16
                assert [p['prediction'] for p in live['points']]==[p['prediction'] for p in offline['points']],label
                if label=='multi-output GRU':assert [p['outputs']['second']['prediction'] for p in live['points']]==[p['outputs']['second']['prediction'] for p in offline['points']]
                assert live['summary']['scored']==0 and live['summary']['RMSE'] is None and all(p['truth'] is None and not p['is_scored'] for p in live['points']);checks.append(label+' live/file exact IEEE prediction equality and no invented scores')
                scaler={'offset':{f:1.25 for f in model['features']},'scale':{f:2.5 for f in model['features']}}
                req.update(input_kind='raw',scaler=scaler);offline=page.evaluate('req=>workerRun(req,false)',req);live=page.evaluate('req=>workerRun(req,true)',req)
                assert not live['errors'] and not offline['errors'] and [p['prediction'] for p in live['points']]==[p['prediction'] for p in offline['points']];checks.append(label+' uses saved training scaling with exact file/live parity')
            req={'model':gru,'data':[{f:.1 for f in gru['features']} for i in range(3)],'mapping':{},'input_kind':'normalized','warmup':0,'targets':{},'sample_interval':1,'speed':'max'}
            gap=page.evaluate('req=>workerRun(req,true,{gap:true})',req);assert gap['errors'] and gap['summary']['status']=='failed' and gap['summary']['processed']==0 and not gap['points']
            interrupted=page.evaluate('req=>workerRun(req,true,{overflow:true})',req);assert interrupted['errors'] and interrupted['summary']['processed']==len(interrupted['points'])==2;checks.append('sequence gap rejects batch before execution; later float32 overflow retains exactly the two completed points')
            browser.close()
    finally:server.shutdown();server.server_close()
    out=ROOT/'reports/live-worker';out.mkdir(parents=True,exist_ok=True);(out/'report.json').write_text(json.dumps({'checks':checks,'environment':'actual browser workers with public/generated models'},ensure_ascii=False,indent=2),encoding='utf-8');print('PASS actual live kernel checks:',len(checks))
if __name__=='__main__':main()
