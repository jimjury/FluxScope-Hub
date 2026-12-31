from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
with sync_playwright() as p:
 browser=p.chromium.launch();page=browser.new_page(viewport={'width':375,'height':812},is_mobile=True,has_touch=True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));calls=[]
 def route(r):
  path=r.request.url.split('https://server.test')[-1]
  if path=='/api/jobs':
   body=r.request.post_data_json;calls.append(body)
   if body.get('compute_token')!='good-token':return r.fulfill(status=403,body='COMPUTE_AUTH')
   if body['action']=='history':
    assert body['job']=='0'*32
    return r.fulfill(json={'items':[{'job':'a'*32,'status':'running','model':'GRU'}],'total':1,'next_offset':1})
   return r.fulfill(json={'status':'running','processed':1,'total':20})
  if path.startswith('/api/resources'):return r.fulfill(json={'bulk':True,'items':[]})
  file=ROOT/'web/portal'/path.lstrip('/')
  if file.is_file():return r.fulfill(body=file.read_bytes(),content_type={'.js':'text/javascript','.css':'text/css','.html':'text/html','.svg':'image/svg+xml'}[file.suffix])
  return r.fulfill(status=404,body='Unavailable')
 page.route('**/*',route);page.goto('https://server.test/compute.html')
 page.locator('#compute-token').fill('bad-token');page.get_by_role('button',name='加载 / 刷新任务').click();expect(page.get_by_text('COMPUTE_AUTH',exact=False)).to_be_visible()
 page.locator('#compute-token').fill('good-token');page.get_by_role('button',name='加载 / 刷新任务').click();expect(page.locator('#server-job-list option')).to_have_count(2)
 page.locator('#forget-compute').click();expect(page.locator('#server-job-list option')).to_have_count(1);expect(page.get_by_role('button',name='查询选中任务')).to_be_disabled()
 page.locator('#compute-token').fill('good-token');page.get_by_role('button',name='加载 / 刷新任务').click();expect(page.locator('#server-job-list option')).to_have_count(2)
 # An old request must not repopulate a list after its credentials are forgotten.
 # The original load function performs only synchronous generation/DOM work after awaiting call().
 # A task queued from that call's finally runs after the consumer's microtask checkpoint.
 page.evaluate("""()=>{const original=call;window.oldHistoryConsumed=false;call=async(...args)=>{
   const tracked=args[0]==='history';try{return await original(...args)}finally{
    if(tracked)setTimeout(()=>{window.oldHistoryConsumed=true},0);
   }};}""")
 held=[]
 page.route('**/api/jobs',lambda r:held.append(r) if r.request.post_data_json['action']=='history' else r.fallback())
 page.get_by_role('button',name='加载 / 刷新任务').click()
 page.wait_for_function("document.querySelector('#server-job-list').parentElement.querySelector('[role=status]').textContent.includes('正在')")
 assert len(held)==1
 page.locator('#forget-compute').click()
 held[0].fulfill(json={'items':[{'job':'b'*32,'status':'running','model':'GRU'}],'total':1,'next_offset':1})
 page.wait_for_function('window.oldHistoryConsumed===true')
 expect(page.locator('#server-job-list option')).to_have_count(1)
 expect(page.get_by_role('button',name='查询选中任务')).to_be_disabled()
 expect(page.get_by_role('button',name='加载 / 刷新任务')).to_be_enabled()
 page.unroute('**/api/jobs')
 page.locator('#compute-token').fill('good-token');page.get_by_role('button',name='加载 / 刷新任务').click();expect(page.locator('#server-job-list option')).to_have_count(2)
 page.locator('#server-job-list').select_option('a'*32);page.get_by_role('button',name='查询选中任务').click();expect(page.locator('#job-id')).to_have_value('a'*32)
 page.wait_for_function("document.getElementById('message').textContent.includes('running')")
 assert any(c['action']=='status' and c['job']=='a'*32 for c in calls)
 assert not any(c['action']=='start' for c in calls)
 for width in (320,375,680,768,1024,1440):
  page.set_viewport_size({'width':width,'height':900})
  box=page.get_by_role('heading',name='服务器历史任务').locator('..')
  assert box.evaluate('e=>e.scrollWidth<=e.clientWidth')
 assert not errors,errors
 browser.close()
print('PASS actual mobile history buttons: denied/retry, known job recovery, no duplicate task, six panel widths; mocked server')
