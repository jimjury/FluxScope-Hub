"""PC workspace browser regression over HTTPS, with no ESP32 endpoint or hardware."""
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
import hashlib
payload=b'V,SOC\n0.5,0.8\n';digest=hashlib.sha256(payload).hexdigest()
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]/'web/portal'
groups={'models':[{'id':'m','original_id':'m','name':'GRU','features':['V'],'signature':'s'}],
 'weights':[{'id':'w'+str(i),'name':'权重 '+str(i),'model_id':'m','model_signature':'s','warmup':1} for i in range(756)],
 'datasets':[{'id':'d','name':'测试数据','kind':'normalized','columns':['V'],'rows':3,'target':'SOC','files':{'path':{'sha256':digest,'size':len(payload),'name':'test.csv'}}}]}
counts={k:len(v) for k,v in groups.items()}
with sync_playwright() as p:
 b=p.chromium.launch();page=b.new_page();errors=[];actions=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 def handle(r):
  u=urlsplit(r.request.url)
  if u.path=='/health':return r.fulfill(json={'status':'ok','service':'FluxScope resource gateway','pc_workspace':True})
  if u.path.startswith('/api/'):
   assert not u.path.startswith('/api/device') and not u.path.startswith('/api/hub')
   if r.request.headers.get('authorization')!='Bearer demo-read':return r.fulfill(status=401,body='Unauthorized')
   if u.path=='/api/resources':
    q=parse_qs(u.query)
    if q.get('view')==['index']:
     items=[{**{k:v for k,v in x.items() if k!='files'},'category':g} for g,rows in groups.items() for x in rows];part=int(q.get('part',['0'])[0])
     return r.fulfill(json={'format':'fluxscope.catalog.v1','revision':'a'*64,'part':part,'next':part+1 if (part+1)*200<len(items) else None,'items':items[part*200:(part+1)*200],'total':len(items),'counts':counts})
    g=q['group'][0];rows=groups[g]
    if q.get('view')==['detail']:
     item=next(x for x in rows if x['id']==q['id'][0]);return r.fulfill(json={'revision':'a'*64,'item':{**item,'files':item.get('files',{})}})
    if q.get('all')==['1']:return r.fulfill(json={'bulk':True,'items':rows,'group':g,'counts':counts})
    return r.fulfill(json={'paged':True,'items':rows[:24],'group':g,'counts':counts,'total':len(rows),'page':1})
   if u.path=='/api/blobs/'+digest:return r.fulfill(body=payload,content_type='application/octet-stream')
   if u.path=='/api/jobs':
    body=r.request.post_data_json;assert body['compute_token']=='demo-compute';actions.append(body['action'])
    if body['action']=='start':return r.fulfill(json={'status':'accepted','job':body['job']})
    if body['action']=='status':return r.fulfill(json={'status':'completed','processed':3,'total':3})
    return r.fulfill(json={'status':'completed','full_rows':3,'warmup':1,'chart_stride':1,'outputs':[{'id':'prediction','label':'SOC'}],'features':['V'],'points':[[i,i,99-i,100-i,1] for i in range(3)],'metrics':{'RMSE':1,'MAE':1}})
   return r.fulfill(status=404)
  name=u.path.lstrip('/') or 'pc.html'
  if name not in ('pc.html','pc.js','portal.css','resources.html','resources.js','resource-catalog.js','device-session.js','compute.html','compute.js','cloud-client.js','action-icons.js','mobile-history.js'):return r.fulfill(status=404)
  mime='text/html' if name.endswith('.html') else 'text/css' if name.endswith('.css') else 'application/javascript'
  return r.fulfill(body=(ROOT/name).read_bytes(),content_type=mime)
 page.route('https://pc.test/**',handle);page.goto('https://pc.test/')
 expect(page.locator('#connection')).to_have_text('服务在线')
 page.get_by_text('打开资源库',exact=True).click();page.locator('#read-token').fill('wrong');page.locator('#auth-load').click();expect(page.locator('#message')).to_contain_text('HTTP 401')
 page.locator('#read-token').fill('demo-read');page.locator('#auth-load').click();expect(page.locator('#resource-count')).to_have_text('758 项');page.select_option('#group','datasets');expect(page.locator('#resource-count')).to_have_text('1 项');page.click('.catalog-row button');expect(page.locator('#detail-files a')).to_have_count(1)
 with page.expect_download() as dl:page.locator('#detail-files a').first.click()
 assert dl.value.path().read_bytes()==payload
 expect(page.locator('#detail-status')).to_contain_text('下载校验通过');page.click('#detail-close')
 page.locator('#group').select_option('weights');expect(page.locator('#resource-count')).to_have_text('756 项');page.locator('.catalog-row button').first.focus()
 # A queued close callback must not steal a newer explicit focus after a category change.
 page.evaluate("document.getElementById('resource-detail').dispatchEvent(new Event('close'))")
 expect(page.locator('.catalog-row button').first).to_be_focused()
 page.keyboard.press('End');expect(page.locator('.catalog-row').last).to_contain_text('权重 755')
 page.locator('#home').click();expect(page.locator('#connection')).to_have_text('服务在线')
 page.get_by_text('打开推理观测台',exact=True).click();page.locator('#read-token').fill('demo-read');page.locator('#auth-load').click();expect(page.locator('#start')).to_be_enabled()
 page.locator('#compute-token').fill('demo-compute');page.locator('#start').click();expect(page.locator('#charts canvas')).to_have_count(2,timeout=20000)
 assert actions==['start','status','result'],actions
 assert not errors,errors
 b.close();print('PASS: independent PC HTTPS entry, auth rejection, resources and remote inference UI without ESP32')
