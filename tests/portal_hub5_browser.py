"""Browser regression with a fake USB gateway; no physical device or credentials."""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]/'web/portal'
data=[{'id':str(i),'original_id':'d'+str(i),'name':'Dataset '+str(i),'kind':'normalized','columns':['V','I','T','SOC'],'rows':64,'target':'SOC','files':{'parquet':{'sha256':'a'*64,'size':1000,'name':'data.parquet'}}} for i in range(32)]
models=[{'id':'model','original_id':'m','name':'GRU','features':['V','I','T'],'signature':'sig','adapter':'builtin','files':{}}]
weights=[{'id':'weight'+str(i),'name':'Weight '+str(i),'model_id':'m','model_signature':'sig','files':{'path':{'sha256':'b'*64,'size':4096,'name':'weight-'+str(i)+'.pt'}},'warmup':31} for i in range(756)]
groups={'datasets':data,'models':models,'weights':weights};counts={k:len(v) for k,v in groups.items()}
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True);page=browser.new_page();errors=[];requests=[];actions=[];attempts={};wifi_posts=[]
 page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 def route(r):
  from urllib.parse import urlsplit,parse_qs
  u=urlsplit(r.request.url)
  if u.path=='/api/device/status':return r.fulfill(json={'cloud_url':'https://example.test','busy':False})
  if u.path=='/api/hub/resources':
   q=parse_qs(u.query)
   if q.get('view')==['index']:
    items=[{**{k:v for k,v in x.items() if k!='files'},'category':g} for g,rows in groups.items() for x in rows]
    part=int(q.get('part',['0'])[0]);requests.append('index')
    return r.fulfill(json={'format':'fluxscope.catalog.v1','revision':'a'*64,'part':part,'next':part+1 if (part+1)*200<len(items) else None,'items':items[part*200:(part+1)*200],'total':len(items),'counts':counts})
   g=q['group'][0];requests.append(g)
   if q.get('view')==['detail']:return r.fulfill(json={'revision':'a'*64,'item':next(x for x in groups[g] if x['id']==q['id'][0])})
   if q.get('all')==['1']:
    assert q.get('purpose')==['select']
    return r.fulfill(json={'bulk':True,'items':groups[g],'group':g,'counts':counts})
   n=int(q['page'][0]);limit=int(q['limit'][0]);assert limit==24
   term=q.get('q',[''])[0].lower();items=[x for x in groups[g] if term in x['name'].lower()]
   k=(g,n,term);attempts[k]=attempts.get(k,0)+1
   if k==('weights',1,'') and attempts[k]==1:return r.fulfill(status=429,body='busy')
   if k==('weights',2,'') and attempts[k]<=2:return r.fulfill(status=504,body='timeout')
   return r.fulfill(json={'paged':True,'items':items[(n-1)*limit:n*limit],'group':g,'counts':counts,'total':len(items),'page':n,'pages':max(1,(len(items)+limit-1)//limit)})
  if u.path=='/api/hub/jobs':
   body=r.request.post_data_json;actions.append(body['action'])
   if body['action']=='start':return r.fulfill(json={'job':body['job'],'status':'accepted'})
   if body['action']=='status':return r.fulfill(json={'status':'completed','total':64,'processed':64})
   return r.fulfill(json={'status':'completed','full_rows':64,'chart_stride':1,'warmup':31,'outputs':[{'id':'prediction','label':'SOC','unit':'%'}],'features':['V','I','T'],'points':[[i,i,100-i,99-i,1,2,3] for i in range(64)],'metrics':{'RMSE':1,'MAE':1,'total_wall_seconds':1}})
  if u.path=='/api/wifi/connect':wifi_posts.append(r.request.post_data_json);return r.fulfill(json={})
  if u.path=='/api/session/heartbeat':return r.fulfill(json={})
  name=u.path.lstrip('/')
  if name in ('resources.html','resources.js','resource-catalog.js','device-session.js','cloud-client.js','action-icons.js','mobile-history.js','portal.css','compute.html','compute.js','network.html','portal.js'):
   mime='text/html' if name.endswith('.html') else 'text/css' if name.endswith('.css') else 'application/javascript'
   return r.fulfill(body=(ROOT/name).read_bytes(),content_type=mime)
  return r.fulfill(status=404,body='')
 page.route('http://hub.test/**',route)
 page.goto('http://hub.test/resources.html')
 expect(page.locator('#resource-count')).to_have_text('789 项')
 assert requests==['index']*4,requests
 before=len(requests)
 page.select_option('#group','weights');expect(page.locator('#resource-count')).to_have_text('756 项')
 assert page.locator('.catalog-row').count()<30
 page.locator('.catalog-row button').first.focus();page.keyboard.press('End')
 expect(page.locator('.catalog-row').last).to_contain_text('Weight 755')
 page.select_option('#group','datasets');page.fill('#search','Dataset 29');expect(page.locator('#resource-count')).to_have_text('1 项')
 assert len(requests)==before,'Search and filters must use the complete local index'
 page.click('.catalog-row button');expect(page.locator('#detail-files')).to_contain_text('Parquet')
 page.click('#detail-close');assert page.locator('.eyebrow').count()==0
 page.goto('http://hub.test/network.html');assert page.locator('.eyebrow').count()==0;page.locator('#password').fill('test-only-secret')
 page.locator('#toggle-password').click();expect(page.locator('#password')).to_have_attribute('type','text')
 expect(page.locator('#password')).to_have_value('test-only-secret')
 page.locator('#toggle-password').click();expect(page.locator('#password')).to_have_attribute('type','password')
 page.locator('#toggle-password').click();page.locator('#ssid').fill('test-network');page.locator('#connect').click()
 expect(page.locator('#password')).to_have_value('');expect(page.locator('#password')).to_have_attribute('type','password')
 assert wifi_posts==[{'ssid':'test-network','password':'test-only-secret'}]
 page.goto('http://hub.test/compute.html')
 expect(page.locator('#start')).to_be_enabled(timeout=10000)
 page.locator('#compute-token').fill('test-token');page.locator('#start').click()
 expect(page.locator('#charts canvas')).to_have_count(4,timeout=20000)
 expect(page.locator('#chart-note')).to_contain_text('全量 64 点')
 before=page.locator('#metrics').inner_text();original=page.locator('#charts canvas').first.evaluate("c=>c.toDataURL()")
 page.locator('#show-warm').click();expect(page.locator('#show-warm')).to_have_attribute('aria-pressed','false')
 assert page.locator('#charts canvas').first.evaluate("c=>c.toDataURL()")!=original
 page.locator('#show-pred').click();expect(page.locator('#charts article').first.locator('small')).to_have_text('真值')
 page.locator('#show-truth').click();expect(page.locator('#charts article').first.locator('small')).to_have_text('曲线已隐藏')
 page.locator('#show-pred').click();page.locator('#show-warm').click();page.locator('#show-truth').click()
 assert page.locator('#charts canvas').first.evaluate("c=>c.toDataURL()")==original
 assert page.locator('#metrics').inner_text()==before
 assert actions==['start','status','result'],actions
 assert not errors,errors
 browser.close()
 print('PASS: complete index/local filters/last entry; remote select/start/result charts')
