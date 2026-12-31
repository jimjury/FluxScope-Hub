"""Real authenticated HTTP catalog + browser actions; synthetic resource bytes, no hardware."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import hashlib, json, os, sys, tempfile, time, re
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from share_vm import ReadServer
from playwright.sync_api import sync_playwright, expect

ENGINE=os.environ.get('FLUX_CATALOG_BROWSER','chromium')
OUT=ROOT/'reports/resource-library'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
TOKEN='catalog-test-only-'+'a'*32
raw=b'{"fixture":"resource catalog download"}'
sha=hashlib.sha256(raw).hexdigest()
catalog={'models':[],'weights':[],'datasets':[]}
for task in ('soc','soh','rul'):
    model={'id':hashlib.sha256(task.encode()).hexdigest(),'original_id':task+'-model','name':'CNN · SOHUDA / MK-MMD' if task=='soh' else task.upper()+' model','task_profile':{'id':task},'files':{}}
    catalog['models'].append(model)
    count=330 if task=='soh' else 116 if task=='soc' else 1
    for i in range(count):
        catalog['datasets'].append({'id':hashlib.sha256((task+'d'+str(i)).encode()).hexdigest(),'original_id':task+'d'+str(i),'name':task.upper()+' 数据 '+str(i),'task_profile':{'id':task},'kind':'normalized','collection':task.upper()+' 实验','files':{'path':{'name':task+'-data.json','size':len(raw),'sha256':sha}}})
        catalog['weights'].append({'id':hashlib.sha256((task+'w'+str(i)).encode()).hexdigest(),'original_id':task+'w'+str(i),'model_id':model['original_id'],'name':task.upper()+f' · SourceCell {i//10+1} → TargetCell {i%10+1}','collection':task.upper()+' 实验','files':{'path':{'name':'weight.flux.json','size':len(raw),'sha256':sha}}})
catalog['datasets'][0]['name']='长名称'+('没有空格的实验资源'*18)
catalog['weights'][-1]['browser_status']='BROWSER_UNSUPPORTED'
name_fixture=os.environ.get('FLUX_CATALOG_NAME_FIXTURE')
soh_names=json.loads(Path(name_fixture).read_text(encoding='utf-8')) if name_fixture else [f'SourceNCM25 · {i//10+1} → TargetNCA25 · {i%10+1}' for i in range(330)]
assert len(soh_names)==330 and len(set(soh_names))==330
for group in ('datasets','weights'):
    for i,row in enumerate(r for r in catalog[group] if r.get('task_profile',{}).get('id')=='soh' or r.get('model_id')=='soh-model'):
        row['name']=soh_names[i]
TOTAL=sum(map(len,catalog.values()))
state={'fail':False,'delay':False,'calls':[],'retry':True,'server':'https://catalog.test'}
with tempfile.TemporaryDirectory() as tmp:
    f=Path(tmp)/'resource.json';f.write_bytes(raw)
    server=ReadServer(('127.0.0.1',0),TOKEN,(catalog,{sha:(f,len(raw),f.stat().st_mtime_ns)}))
    Thread(target=server.serve_forever,daemon=True).start()
    origin='http://127.0.0.1:'+str(server.server_port)
    class Proxy(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            path=urlsplit(self.path).path
            def send(status,data,kind='application/json',extra=None):
                if not isinstance(data,bytes):data=json.dumps(data).encode()
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
                for k,v in (extra or {}).items():self.send_header(k,v)
                self.end_headers()
                try:self.wfile.write(data)
                except (BrokenPipeError,ConnectionResetError):pass
            if path=='/api/device/status':return send(200,{'busy':False,'cloud_url':state['server']})
            if path=='/api/hub/resources':
                state['calls'].append(self.path)
                if self.headers.get('X-Flux-Server')!=state['server']:return send(409,{'error':'SERVER_CHANGED'})
                if state['fail']:return send(503,{'error':'test unavailable'})
                if state['retry'] and 'view=index' in self.path:
                    state['retry']=False;return send(429,{'error':'test busy'})
                if state['delay'] and 'part=1' in self.path:time.sleep(2)
                try:
                    query=urlsplit(self.path).query
                    # Cancellation here deliberately exercises an incomplete legacy
                    # transfer; a complete bounded snapshot has no second part.
                    if state['delay']:query='&'.join(p for p in query.split('&') if not p.startswith('bulk='))
                    with urlopen(Request(origin+'/api/resources?'+query,headers={'Authorization':'Bearer '+TOKEN}),timeout=10) as r:return send(200,r.read())
                except HTTPError as e:return send(e.code,e.read())
            if path=='/api/hub/blob':return send(200,raw,'application/octet-stream',{'Content-Disposition':'attachment; filename=weight.flux.json'})
            p=ROOT/'web/portal'/path.lstrip('/')
            if p.is_file():return send(200,p.read_bytes(),'text/html' if p.suffix=='.html' else 'text/css' if p.suffix=='.css' else 'application/javascript')
            return send(404,b'')
    proxy=ThreadingHTTPServer(('127.0.0.2',0),Proxy);Thread(target=proxy.serve_forever,daemon=True).start()
    try:
        try:urlopen(origin+'/api/resources?view=index');raise AssertionError('Anonymous index')
        except HTTPError as e:assert e.code==401
        with urlopen(origin+'/resources.html') as r:html=r.read().decode()
        for path in re.findall(r'(?:src|href)="(/[^"?]+\.(?:js|css))"',html):
            with urlopen(origin+path) as r:assert r.status==200 and r.read(),path
        with sync_playwright() as pw:
            browser=getattr(pw,ENGINE).launch();page=browser.new_page(viewport={'width':1440,'height':900});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda d:d.accept())
            started=time.monotonic();page.goto(origin+'/resources.html');page.fill('#read-token',TOKEN);page.click('#auth-load')
            expect(page.locator('#resource-count')).to_have_text(str(TOTAL)+' 项',timeout=15000)
            # Pure actions retain their accessible task names and real link semantics.
            for selector,label in [('#find','搜索'),('.catalog-row button','查看文件')]:
                b=page.locator(selector).first;assert b.inner_text().strip()=='' and b.locator('svg').count()==1
                assert b.get_attribute('aria-label').startswith(label)
                assert b.evaluate('n=>getComputedStyle(n).borderTopWidth')=='0px','Pure icon action must not have a second outer border'
            page.get_by_role('button',name='搜索',exact=True).click()
            cold=time.monotonic()-started
            # Content-measured cards: actual bounds, interior whitespace and virtual
            # offsets, not just a changed view attribute. No resources are fetched.
            layout_requests=server.metrics['requests']
            for width in (320,375,680,768,1024,1440):
                page.set_viewport_size({'width':width,'height':900})
                for mode in ('卡片','列表'):
                    page.get_by_role('button',name=mode,exact=True).click();page.wait_for_timeout(120)
                    report=page.evaluate('''()=>{
                      const list=document.getElementById('list'),cards=[...document.querySelectorAll('.catalog-row')],bad=[],r=e=>e.getBoundingClientRect();
                      if(document.documentElement.scrollWidth>innerWidth+1)bad.push('document overflow');
                      for(const card of cards){const b=r(card),info=card.querySelector('.catalog-info'),button=card.querySelector('button'),a=r(button);
                        if(card.scrollWidth>card.clientWidth+1||card.scrollHeight>card.clientHeight+1)bad.push('card overflow');
                        if(a.left<b.left||a.right>b.right+1||a.bottom>b.bottom+1||a.top<b.top)bad.push('action outside');
                        if(Math.min(a.width,a.height)<43)bad.push('small target');
                        if(list.dataset.layout==='grid'&&b.bottom-Math.max(r(info).bottom,a.bottom)>14)bad.push('empty card interior');
                      }
                      for(let i=0;i<cards.length;i++)for(let j=i+1;j<cards.length;j++){const a=r(cards[i]),b=r(cards[j]);if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)bad.push('virtual overlap')}
                      return {bad,count:cards.length,heights:cards.map(e=>e.offsetHeight)};
                    }''')
                    assert not report['bad'],(width,mode,report)
                    expect(page.get_by_role('button',name=mode,exact=True)).to_have_attribute('aria-pressed','true')
                    visuals=page.evaluate('''()=>{const group=document.querySelector('.catalog-view-controls'),on=group.querySelector('[aria-pressed=true]'),off=group.querySelector('[aria-pressed=false]');return {outer:getComputedStyle(group).borderTopWidth,on:getComputedStyle(on).backgroundColor,off:getComputedStyle(off).backgroundColor,panel:getComputedStyle(document.querySelector('.catalog-panel')).borderTopWidth}}''')
                    assert visuals['outer']=='0px' and visuals['panel']=='0px' and visuals['on']!=visuals['off'],visuals
                    expect(page.locator('#catalog-sd-link')).to_be_hidden() # This phase is a direct cloud host.
                    assert report['count']<45,report
                    page.locator('.catalog-row button').first.focus();page.keyboard.press('End')
                    expect(page.locator('.catalog-row[aria-posinset="'+str(TOTAL)+'"]')).to_have_count(1)
                    assert page.locator('.catalog-row').evaluate_all("es=>es.every((e,i)=>!i||+es[i-1].getAttribute('aria-posinset')<+e.getAttribute('aria-posinset'))"),'Virtual DOM order diverged from resource order'
                    assert page.evaluate("document.activeElement.closest('.catalog-row').getAttribute('aria-posinset')")==str(TOTAL)
                    page.keyboard.press('Shift+Tab');assert page.evaluate("document.activeElement.closest('.catalog-row').getAttribute('aria-posinset')")==str(TOTAL-1)
                    page.keyboard.press('Home');expect(page.locator('.catalog-row[aria-posinset="1"]')).to_have_count(1)
                    if width in (375,1440):page.screenshot(path=str(OUT/f'content-{mode}-{width}.png'),full_page=True)
            assert server.metrics['requests']==layout_requests,'Display changes fetched resources'
            page.locator('.catalog-row button').first.focus()
            for width in (375,1440,375):
                page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(100)
                assert page.evaluate("document.activeElement.closest('.catalog-row')?.getAttribute('aria-posinset')")== '1','Resize lost the active resource'
            page.get_by_role('button',name='列表',exact=True).click()
            before=server.metrics['requests'];assert server.metrics['last_route']=='catalog'
            assert page.locator('.catalog-row').count()<30
            page.select_option('#task','soh');expect(page.locator('#resource-count')).to_have_text('661 项')
            page.select_option('#group','weights');expect(page.locator('#resource-count')).to_have_text('330 项')
            for width in (375,1440):
                page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(100)
                title=page.locator('.catalog-info strong').first
                expect(title).to_have_text(soh_names[0])
                assert title.evaluate('e=>e.scrollHeight<=e.clientHeight+1'),'Representative source/target name was clipped'
                page.screenshot(path=str(OUT/f'list-{width}.png'),full_page=True)
            page.locator('.catalog-row button').first.focus();page.keyboard.press('End')
            expect(page.locator('.catalog-row').last).to_contain_text(soh_names[-1])
            assert page.locator('.catalog-row').count()<30
            page.fill('#search',soh_names[-1]);expect(page.locator('#resource-count')).to_have_text('1 项')
            assert server.metrics['requests']==before,'Filtering downloaded resources or refetched catalog'
            page.click('.catalog-row button');expect(page.locator('#detail-files a')).to_have_count(1)
            assert page.locator('#detail-files a').evaluate('n=>getComputedStyle(n).borderTopWidth')=='0px'
            expect(page.locator('#detail-meta')).to_contain_text('CNN · SOHUDA / MK-MMD')
            with page.expect_download() as download:page.click('#detail-files a')
            path=download.value.path();assert Path(path).read_bytes()==raw
            expect(page.locator('#detail-status')).to_have_text('下载校验通过')
            page.keyboard.press('Escape');expect(page.locator('#resource-detail')).not_to_be_visible()
            page.locator('#search').focus();page.evaluate("document.getElementById('resource-detail').dispatchEvent(new Event('close'))");expect(page.locator('#search')).to_be_focused()
            page.evaluate("window.__catalogFetch=window.fetch;window.fetch=(...a)=>String(a[0]).includes('view=detail')?new Promise(r=>setTimeout(r,250)).then(()=>window.__catalogFetch(...a)):window.__catalogFetch(...a)")
            page.click('.catalog-row button');page.evaluate("document.getElementById('resource-detail').dispatchEvent(new Event('close'))");expect(page.locator('#detail-files a')).to_have_count(1);expect(page.locator('#resource-detail')).to_be_visible();page.click('#detail-close')
            page.evaluate('window.fetch=window.__catalogFetch;delete window.__catalogFetch')
            page.select_option('#task','rul');page.select_option('#group','');page.fill('#search','');expect(page.locator('#resource-count')).to_have_text('3 项')
            page.locator('.catalog-row').filter(has_text='使用专业版或云端推理').get_by_role('button').click();expect(page.locator('#detail-meta')).to_contain_text('使用专业版或云端推理');page.click('#detail-close')
            page.select_option('#task','');page.fill('#search','长名称');expect(page.locator('#resource-count')).to_have_text('1 项')
            for width in (320,375,680,768,1024,1440):
                page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(100)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
                page.click('.catalog-row button');expect(page.locator('#detail-files a')).to_have_count(1)
                assert page.locator('#resource-detail').evaluate('e=>e.scrollWidth<=e.clientWidth+1'),width
                for selector in ('#find','#load','#detail-files a'):
                    icon=page.locator(selector).first;assert icon.inner_text().strip()=='' and icon.locator('svg').count()==1
                    box=icon.bounding_box();assert min(box['width'],box['height'])>=43,(width,selector,box)
                    assert icon.locator('svg').evaluate('e=>e.getBoundingClientRect().width')==16
                assert page.locator('#detail-files a').get_attribute('download'), 'Download must remain a real file link'
                assert page.locator('#detail-files a').evaluate('e=>{let a=e.getBoundingClientRect(),p=e.parentElement.getBoundingClientRect();return a.left>=p.left&&a.right<=p.right+1&&a.top>=p.top&&a.bottom<=p.bottom+1}')
                close=page.locator('#detail-close');assert close.inner_text().strip()=='' and close.get_attribute('aria-label')=='关闭' and close.locator('svg').count()==1
                box=close.bounding_box();assert abs(box['width']-box['height'])<1 and min(box['width'],box['height'])>=47
                if width in (375,1440):page.screenshot(path=str(OUT/f'library-{width}.png'),full_page=True)
                page.click('#detail-close')
            page.evaluate("document.documentElement.style.zoom='2'");page.wait_for_timeout(100)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.evaluate("document.documentElement.style.zoom='1'")
            # Server index changes invalidate old details; refresh obtains a coherent new revision.
            page.select_option('#task','soh');page.select_option('#group','weights');page.fill('#search',soh_names[-1]);expect(page.locator('#resource-count')).to_have_text('1 项')
            for row in server.catalog_summaries:
                if row['category']=='weights' and row['task_profile']=='soh':row['model_name']='Updated CNN'
            server.catalog_revision='e'*64
            page.click('.catalog-row button');expect(page.locator('#detail-status')).to_contain_text('HTTP 409');expect(page.locator('#detail-files a')).to_have_count(0);page.click('#detail-close')
            page.click('#load');expect(page.locator('#message')).to_contain_text('目录 '+str(TOTAL)+' 项')
            expect(page.locator('.catalog-meta')).to_contain_text('Updated CNN')
            before=server.metrics['bytes_sent'];page.click('#load');expect(page.locator('#load')).to_be_enabled()
            assert server.metrics['bytes_sent']-before<2000,'Unchanged index was retransmitted'
            # Authorization changes must remove prior private results, including failed re-authentication.
            page.locator('#direct-auth summary').click();page.fill('#read-token','invalid');page.click('#auth-load');expect(page.locator('#message')).to_contain_text('HTTP 401');expect(page.locator('.catalog-row')).to_have_count(0)
            # A second loopback address exercises device mode with real browser HTTP/downloads.
            page.goto('http://127.0.0.2:'+str(proxy.server_port)+'/resources.html');expect(page.locator('#resource-count')).to_have_text(str(TOTAL)+' 项',timeout=20000)
            expect(page.locator('#catalog-sd-link')).to_be_visible();assert page.locator('#catalog-sd-link').get_attribute('href')=='/fluxscope/?entry=sd'
            page.set_viewport_size({'width':375,'height':900});cloud=page.locator('.catalog-source>[aria-current=page]').bounding_box();sd=page.locator('#catalog-sd-link').bounding_box();assert abs(cloud['y']-sd['y'])<1 and sd['x']>=cloud['x']+cloud['width']
            page.screenshot(path=str(OUT/'device-sources-375.png'),full_page=True)
            assert not state['retry'],'429 retry was not exercised'
            page.select_option('#group','weights')
            before=len(state['calls']);page.fill('#search',soh_names[-1]);expect(page.locator('#resource-count')).to_have_text('1 项');assert len(state['calls'])==before
            page.click('.catalog-row button');expect(page.locator('#detail-files a')).to_have_count(1)
            with page.expect_download() as download:page.click('#detail-files a')
            assert Path(download.value.path()).read_bytes()==raw
            page.click('#detail-close')
            page.select_option('#task','soh');page.fill('#search','');expect(page.locator('#resource-count')).to_have_text('330 项');page.locator('.catalog-row button').first.focus();page.keyboard.press('End');old_scroll=page.locator('#list').evaluate('e=>e.scrollTop');assert old_scroll>0
            state['fail']=True;page.click('#load');expect(page.locator('#message')).to_contain_text('HTTP 503',timeout=15000);expect(page.locator('#resource-count')).to_have_text('330 项');assert abs(page.locator('#list').evaluate('e=>e.scrollTop')-old_scroll)<2;state['fail']=False
            page.fill('#search',soh_names[-1]);expect(page.locator('#resource-count')).to_have_text('1 项')
            # A partial new snapshot is explicitly incomplete; cancel does not start downloads or auto-resume.
            server.catalog_revision='f'*64;state['delay']=True;page.click('#load');expect(page.locator('#message')).to_contain_text('正在读取目录：');expect(page.locator('#resource-count')).to_have_text('1 项');page.click('#cancel-load');expect(page.locator('#message')).to_contain_text('已取消');expect(page.locator('#load')).to_be_enabled();state['delay']=False
            page.click('#load');expect(page.locator('#message')).to_contain_text('目录 '+str(TOTAL)+' 项',timeout=20000)
            # A changed device server cannot be silently replaced while reading a bound snapshot.
            state['server']='https://changed.test';page.click('.catalog-row button');expect(page.locator('#detail-status')).to_contain_text('HTTP 409');expect(page.locator('#detail-files a')).to_have_count(0);page.click('#detail-close')
            page.click('#load');expect(page.locator('#message')).to_contain_text('目录 '+str(TOTAL)+' 项',timeout=20000)
            assert not errors,errors
            # A decorative-helper outage must preserve usable named actions and downloads.
            fallback=browser.new_page(viewport={'width':375,'height':812});fallback_errors=[]
            fallback.on('pageerror',lambda e:fallback_errors.append(str(e)))
            fallback.route('**/action-icons.js',lambda r:r.fulfill(status=503,body='Synthetic icon helper outage'))
            fallback.on('dialog',lambda d:d.accept());fallback.goto(origin+'/resources.html')
            fallback.fill('#read-token',TOKEN);fallback.click('#auth-load');expect(fallback.locator('#resource-count')).to_have_text(str(TOTAL)+' 项')
            expect(fallback.get_by_role('button',name='搜索',exact=True)).to_have_text('搜索')
            fallback.select_option('#group','weights');fallback.fill('#search',soh_names[-1]);fallback.click('#find');expect(fallback.locator('#resource-count')).to_have_text('1 项')
            fallback.locator('.catalog-row button').click();expect(fallback.locator('#detail-files a')).to_have_count(1)
            with fallback.expect_download() as download:fallback.locator('#detail-files a').click()
            assert Path(download.value.path()).read_bytes()==raw and not fallback_errors,fallback_errors
            assert fallback.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            fallback.close();browser.close()
        (OUT/'result.json').write_text(json.dumps({'status':'PASS','engine':ENGINE,'resources':TOTAL,'cold_seconds':cold,'checks':['authenticated complete index','330 SOH weights and inherited classification','future task','bounded DOM and keyboard last item','local full search without requests','real selected download and hash','six widths and 200%','detail revision conflict','unchanged index short response','failed re-auth clears prior data','real HTTP device forwarder and 429 retry','503 preserves complete catalog','cancel then explicit refresh','changed device server rejected','symbol geometry and accessible link download semantics','strict CSP icon helper 503 preserves named search/detail and actual download'],'hardware_verified':False},ensure_ascii=False,indent=2),encoding='utf-8')
        print('PASS real catalog HTTP/browser:',ENGINE,TOTAL)
    finally:proxy.shutdown();proxy.server_close();server.shutdown();server.server_close()
