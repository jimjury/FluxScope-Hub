"""Indexed SD selection, real GRU and metadata persistence with simulated device I/O."""
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit, parse_qs
import hashlib, json, re, os
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
BROWSER=os.environ.get('FLUX_SD_BROWSER','chromium')
OUT=ROOT/'reports/sd-catalog'/BROWSER;OUT.mkdir(parents=True,exist_ok=True)
model=json.loads((ROOT/'runtime/site/demo/model.flux.json').read_text(encoding='utf-8'))
model['outputs']=[{'id':'SOC','label':'SOC','unit':'%','factor':100}]
MODEL=json.dumps(model,ensure_ascii=False).encode()
FEATURES=model['features']
def data(offset):
    return (','.join(FEATURES+['SOC','time'])+'\n'+''.join(','.join([str((i+offset)/100)]*len(FEATURES)+[str(i/100),str(i)])+'\n' for i in range(40))).encode()
FILES={'pan':data(0),'lg':data(0),'raw':data(2),'m-pan':MODEL,'m-lg':MODEL}
def resource(key,kind,dataset,group=''):
    ismodel=kind=='model';raw=FILES[key]
    meta={'dataset':dataset,'dataset_name':'LG HG2' if dataset=='lg' else 'Panasonic','temperature':'25','condition':'HWFET'}
    if ismodel:meta.update(collection=group,model_name='GRU · '+' / '.join(FEATURES),weight_name=group+' · 25°C · HWFET',warmup=0)
    else:meta.update(target='SOC',target_factor=100,time='time',warmup=0)
    return {'id':key,'name':group+' [412dbb].flux.json' if ismodel else meta['dataset_name']+' · 25°C · HWFET',
            'kind':kind,'path':('models/'+key+'.flux.json' if ismodel else 'datasets/'+key+'.csv'),
            'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'metadata':meta,
            **({} if ismodel else {'input_kind':'raw' if key=='raw' else 'normalized'})}
PAGES={'data':[resource('pan','dataset','first'),resource('lg','dataset','lg'),resource('raw','dataset','lg')],
       'panasonic':[resource('m-pan','model','first','Panasonic · Bottleneck-level')],
       'lgmodels':[resource('m-lg','model','lg','LG · GRU-level')]}
FILES.update({'soh-data':data(3),'soh-model':MODEL})
PAGES['sohdata']=[resource('soh-data','dataset','soh')]
PAGES['sohmodels']=[resource('soh-model','model','soh','SOH catalog fixture')]
for key in ('sohdata','sohmodels'):
    PAGES[key][0]['metadata'].update(task_profile='soh',dataset_name='SOH fixture')
INDEX=[{'id':key,'kind':items[0]['kind'],'group':items[0]['metadata'].get('collection',''),
        **({'task_profile':'soh'} if key.startswith('soh') else {}),
        'path':f'catalogs/{key}/manifest.json','bytes':100,'sha256':'a'*64} for key,items in PAGES.items()]
state={'ejected':False,'generation':7,'active':None,'reads':0,'fail':False,'changes':[]}
def ready(page):
 expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false')
 expect(page.locator('#sdLoad')).to_be_enabled()

class Handler(SimpleHTTPRequestHandler):
    def translate_path(self,path):
        path=urlsplit(path).path
        if path.startswith('/fluxscope/'):return str(ROOT/'runtime/site'/path[len('/fluxscope/'):])
        return super().translate_path(path)
    def send(self,code,body,headers=None):
        if isinstance(body,dict):body=json.dumps(body,ensure_ascii=False).encode()
        if isinstance(body,str):body=body.encode()
        self.send_response(code)
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.send_header('Content-Length',str(len(body)));self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        q=urlsplit(self.path);query=parse_qs(q.query)
        if q.path=='/api/sd/status':return self.send(200,{'mounted':not state['ejected'],'ejected':state['ejected'],'busy':False})
        if q.path=='/api/sd/catalog':
            page=query.get('catalog',[None])[0]
            if page is not None and page not in PAGES:return self.send(404,'SD_CATALOG_MISSING')
            if state['fail'] and page=='lgmodels':return self.send(503,'SD_READ')
            state['generation']+=1;state['active']=page;state['changes'].append(page)
            return self.send(200,{'format':'fluxscope.sd.v1','generation':state['generation'],
                                 'resources':PAGES[page] if page is not None else PAGES['data'][:1]+PAGES['panasonic'],
                                 **({} if page else {'catalogs':INDEX,'browser_note':'LSTM 等架构使用电脑专业版。'})})
        if q.path=='/api/sd/blob':
            key=query['id'][0]
            if query.get('generation')!=[str(state['generation'])]:return self.send(409,'SD_CHANGED')
            if key not in [r['id'] for r in PAGES.get(state['active'],[])]:return self.send(404,'SD_RESOURCE_MISSING')
            state['reads']+=1;raw=FILES[key];a,b=map(int,re.fullmatch(r'bytes=(\d+)-(\d+)',self.headers['Range']).groups())
            return self.send(206,raw[a:b+1],{'Content-Range':f'bytes {a}-{b}/{len(raw)}'})
        super().do_GET()
    def do_POST(self):
        state['ejected']=self.path=='/api/sd/eject'
        self.send(200,{'mounted':not state['ejected']})
    def log_message(self,*args):pass

server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
try:
    with sync_playwright() as pw:
        engine=getattr(pw,BROWSER)
        kwargs={'channel':os.environ['FLUX_BROWSER_CHANNEL']} if os.environ.get('FLUX_BROWSER_CHANNEL') else {}
        browser=engine.launch(**kwargs)
        page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        url=f'http://127.0.0.1:{server.server_port}/fluxscope/'
        page.goto(url);page.wait_for_selector('#sdOpen',state='attached');click_control(page,'#sdOpen')
        ready(page)
        assert page.evaluate("async()=>{const r=await fetch(new URL('/api/sd/catalog?catalog=unknown',location.href).href);return r.status}")==404,'Unknown catalog cannot masquerade as a valid default page'
        # This existing regression intentionally combines a Panasonic weight with LG test data.
        page.locator('#sdIndependent').check()
        assert page.locator('#sdCollection option').count()==2
        assert not any(x in ('sohdata','sohmodels') for x in state['changes']),'SOC read SOH-tagged pages'
        assert page.locator('#sdDatasetGroup option').count()==3
        assert '[412dbb]' not in page.locator('#sdModel').inner_text()
        assert page.locator('#sdAvailability,#sdHint,#sdSelection').count()==0
        assert 'LSTM 等架构使用电脑专业版。' not in page.locator('#sdDialog').inner_text()
        # A failed group switch must not leave the previous group's resources loadable.
        state['fail']=True;page.select_option('#sdCollection','LG · GRU-level')
        expect(page.locator('#sdStatus')).to_contain_text('读取失败')
        assert page.locator('#sdModel option').count()==1
        state['fail']=False;page.click('#sdRemount');ready(page)
        expect(page.locator('#sdModel')).to_have_value('m-lg')
        page.select_option('#sdCollection','Panasonic · Bottleneck-level');ready(page)
        page.select_option('#sdDatasetGroup','LG HG2');page.select_option('#sdTemp','25');page.select_option('#sdCondition','HWFET')
        expect(page.locator('#sdData')).to_have_value('lg');expect(page.locator('#sdModel')).to_have_value('m-pan')
        page.select_option('#sdKind','raw');expect(page.locator('#sdData')).to_have_value('raw');page.select_option('#sdKind','normalized')
        for width in (320,375,680,768,1024,1440):
            page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(100)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert page.locator('#sdDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            for control in ('sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel'):
                assert page.locator(f'label[for="{control}"]').count()==1
                assert page.locator('#'+control).evaluate('e=>e.getBoundingClientRect().height>=44')
            if width in (375,1440):page.screenshot(path=str(OUT/f'catalog-{width}.png'),full_page=True)
        page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_timeout(100)
        assert page.locator('#sdDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        page.evaluate("document.documentElement.style.zoom='1'")
        page.click('#sdLoad');expect(page.locator('#sdDialog')).not_to_be_visible(timeout=30000)
        assert page.evaluate('selectedData().dataset')=='lg','Weight import changed selected test dataset'
        assert page.evaluate('selectedWeight().dataset')=='first'
        assert page.evaluate('selectedWeight().collection')=='Panasonic · Bottleneck-level'
        assert page.evaluate('selectedModel().name').startswith('GRU · ')
        assert page.evaluate('selectedData().target_factor')==100
        assert page.evaluate('currentTargets().SOC.factor')==100
        reveal_control(page,'#trustedModel').check();set_playback_speed(page,'6')
        page.click('#startBtn');page.wait_for_function("S.summary?.status==='completed'&&!S.active",timeout=30000)
        assert page.evaluate('S.points.length')==40
        assert page.evaluate('S.points[20].outputs.SOC.truth')==20
        assert page.evaluate('S.summary.target_metrics.SOC.scored')==40
        page.screenshot(path=str(OUT/'loaded-inference.png'))
        before=state['reads'];click_control(page,'#sdOpen');ready(page)
        page.select_option('#sdDatasetGroup','LG HG2');page.select_option('#sdData','lg');page.click('#sdLoad')
        expect(page.locator('#sdDialog')).not_to_be_visible(timeout=30000)
        assert state['reads']==before,'Cached files were downloaded again'
        assert page.evaluate("S.catalog.weights.filter(w=>w.source?.kind==='sd').length")==1
        click_control(page,'#sdOpen');ready(page)
        page.select_option('#sdDatasetGroup','Panasonic');expect(page.locator('#sdData')).to_have_value('pan');page.click('#sdLoad')
        expect(page.locator('#sdDialog')).not_to_be_visible(timeout=30000)
        assert page.evaluate("S.catalog.datasets.filter(d=>d.source?.kind==='sd').length")==2,'Equal bytes must preserve distinct dataset configurations'
        page.reload();page.wait_for_function("typeof S!=='undefined'&&S.catalog.weights.some(w=>w.source?.kind==='sd')")
        assert page.evaluate("S.catalog.weights.find(w=>w.source?.kind==='sd').collection")=='Panasonic · Bottleneck-level'
        assert page.evaluate("S.catalog.datasets.some(d=>d.source?.kind==='sd'&&d.dataset_name==='LG HG2')")
        page.goto(url+'?profile=soh');page.wait_for_selector('#sdOpen',state='attached');click_control(page,'#sdOpen');ready(page)
        expect(page.locator('#sdTitle')).to_contain_text('SOH')
        assert page.locator('#sdTemp,#sdCondition,#sdKind').count()==0,'SOH must not create inapplicable SOC filters'
        assert page.locator('#sdCollection option').count()==1
        expect(page.locator('#sdCollection')).to_have_value('SOH catalog fixture')
        assert 'LG HG2' not in page.locator('#sdDatasetGroup').inner_text()
        assert 'Panasonic' not in page.locator('#sdDatasetGroup').inner_text()
        expect(page.locator('#sdModel')).to_have_value('soh-model')
        assert page.locator('#sdModelType option').count()==2
        assert not errors,errors
        browser.close()
finally:server.shutdown();server.server_close()
(OUT/'result.json').write_text(json.dumps({'status':'PASS','engine':BROWSER,'checks':['all indexed groups and LG data','clean model names','independent dataset/weight selection','filters and failed switch recovery','six widths/200%/labels/touch','separate page generations','real GRU/SOC truth factor','cache/dedup/persistence'],'hardware_verified':False},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS indexed SD catalog:',BROWSER)
