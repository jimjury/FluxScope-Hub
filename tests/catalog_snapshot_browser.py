"""Real resource service + real browser: complete snapshot and legacy fallback.

All resources are synthetic metadata. No cloud, board, model or private asset is
represented as tested by this fixture. Network requests are not intercepted.
"""
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import gzip, json, os, sys
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tests'))
from test_catalog_snapshot import serving, TOKEN
from share_vm import canonical

def main():
    engine=os.environ.get('FLUX_TEST_ENGINE','chromium')
    out=ROOT/'reports/catalog-snapshot'/engine
    out.mkdir(parents=True,exist_ok=True)
    report={'status':'RUNNING','checks':[]}
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch()
        try:
            for mode in ('snapshot','legacy','invalid'):
                with serving() as (server,base):
                    valid=(server.catalog_snapshot,server.catalog_snapshot_gzip)
                    if mode=='legacy':
                        server._catalog_index['snapshot']=None  # Same response as a server ignoring bulk=1.
                    if mode=='invalid':
                        payload=json.loads(server.catalog_snapshot)
                        payload['next']=1
                        server._catalog_index['snapshot']=canonical(payload)
                        server._catalog_index['gzip']=gzip.compress(server.catalog_snapshot)
                    context=browser.new_context(viewport={'width':375,'height':812})
                    page=context.new_page()
                    errors=[];requests=[]
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    page.on('request',lambda request:requests.append(request.url))
                    page.goto(base+'/resources.html')
                    page.locator('#read-token').fill(TOKEN)
                    page.click('#auth-load')
                    expect(page.locator('#load')).to_be_enabled(timeout=30000)
                    if mode=='invalid':
                        expect(page.locator('#message')).to_contain_text('目录分块不一致')
                        expect(page.locator('.catalog-row')).to_have_count(0)
                        server._catalog_index['snapshot'],server._catalog_index['gzip']=valid
                        page.click('#load')
                        expect(page.locator('#load')).to_be_enabled(timeout=30000)
                    current=page.evaluate('async()=>{const r=await Cloud.index();return {complete:r.complete,total:r.total,rows:r.items.length}}')
                    assert current=={'complete':True,'total':1542,'rows':1542}
                    index_requests=[url for url in requests if parse_qs(urlsplit(url).query).get('view')==['index']]
                    assert len(index_requests)==(len(server.catalog_parts) if mode=='legacy' else 2 if mode=='invalid' else 1)
                    assert len(index_requests)>1 if mode=='legacy' else True
                    page.select_option('#task','soh')
                    page.select_option('#group','weights')
                    expect(page.locator('#resource-count')).to_have_text('330 项')
                    page.locator('.catalog-row button').first.focus()
                    page.keyboard.press('End')
                    last=page.locator('.catalog-row').last
                    assert last.get_attribute('aria-posinset')=='330'
                    page.locator('.catalog-row button').last.click()
                    expect(page.locator('#detail-status')).not_to_have_text('正在读取文件信息…')
                    expect(page.locator('#detail-meta dd').first).to_contain_text('构造源NCM25')
                    expect(page.locator('#detail-meta dd').first).to_contain_text('构造目标NCA25')
                    page.click('#detail-close')
                    assert not any('/api/blobs/' in url for url in requests)
                    for width in (320,375,680,768,1024,1440):
                        page.set_viewport_size({'width':width,'height':900})
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(mode,width)
                    page.screenshot(path=str(out/(mode+'.png')))
                    assert not errors,errors
                    report['checks'].append({'mode':mode,'rows':1542,'index_requests':len(index_requests),'blob_requests':0})
                    context.close()
            report['status']='PASS'
        finally:
            browser.close()
            (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('PASS:',engine,'complete one-request snapshot, legacy chunks, malformed snapshot rejection/recovery, original names and no asset downloads')

if __name__=='__main__':
    main()
