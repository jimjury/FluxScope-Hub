"""Real UI actions with synthetic archive HTTP data; no device or scientific inference."""
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from functools import partial
from threading import Thread
from urllib.parse import urlsplit,parse_qs
import json,os
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import click_control,reveal_control,set_playback_speed

ROOT=Path(__file__).resolve().parents[1]
ENGINE=os.environ.get('FLUX_BROWSER','chromium')
OUT=ROOT/'reports/ui-conventions'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
MODEL='FixtureCell · Bottleneck-level · 10°C · HWFET [a1b2c3].flux.json'
DATA='sd-data-'+('ab'*32)+'-normalized'
RUN='RUN_20990101123456789_fixture'
ROWS=[{'id':RUN,'model':MODEL,'dataset_id':DATA,'status':'completed','summary':{'RMSE':4.34,'MAE':3.61}},
 {'id':'RUN_remote_'+'a'*64+'_sample_100','model':'模型名称'*40,'dataset_id':'原始资源名称'*70,'status':'interrupted','summary':{}},
 {'id':'RUN_multi','model':'多目标模型','dataset_id':'data','status':'paused','summary':{'outputs':[{'id':'a','label':'输出功率 W'},{'id':'b','label':'无空格长目标'*15}],'target_metrics':{'a':{'RMSE':1},'b':{'RMSE':2}}}}]
state={};results=[]
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,value):
  raw=json.dumps(value,ensure_ascii=False).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  path=urlsplit(self.path).path
  if path=='/api/bootstrap':return self.send({'token':'fixture','catalog':{'models':[],'weights':[],'datasets':[]},'version':'test','root':'synthetic','envs':[],'settings':{}})
  if path=='/api/history':return self.send(state['rows'])
  if path=='/api/run':
   ident=parse_qs(urlsplit(self.path).query)['id'][0];state['loaded'].append(ident)
   return self.send({'id':ident,'status':'completed','request':{'model':{'id':'fixture','name':MODEL,'features':['V'],'outputs':[{'id':'prediction','label':'输出值','unit':'W','factor':1}]},'mapping':{'V':'V'},'warmup':0},'runtime':{'total':2},'summary':{'status':'completed','RMSE':1,'MAE':1,'processed':2},'remote_source':{'model':MODEL,'dataset':DATA},'points':[{'row':i,'prediction':i,'truth':i,'features':[i]} for i in range(2)]})
  if path=='/api/download':
   state['downloads'].append(parse_qs(urlsplit(self.path).query)['path'][0]);raw=b'<html>synthetic archive report</html>';self.send_response(200);self.end_headers();self.wfile.write(raw);return
  if path.startswith('/api/'):return self.send({})
  return super().do_GET()
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or b'{}')
  if self.path=='/api/delete-run':state['deleted'].append(body['id']);state['rows']=[r for r in state['rows'] if r['id']!=body['id']];return self.send({'deleted':body['id'],'recoverable':True})
  if self.path=='/api/control':state['controls'].append(body)
  return self.send({})

def archive(page):
 click_control(page,'[data-tab="history"]');expect(page.locator('.history-row')).to_have_count(len(state['rows']))

def geometry(page):
 return page.evaluate('''()=>{
  const errors=[],rect=e=>e.getBoundingClientRect(),inside=(a,b)=>a.left>=b.left-1&&a.right<=b.right+1&&a.top>=b.top-1&&a.bottom<=b.bottom+1;
  if(document.documentElement.scrollWidth>innerWidth+1)errors.push('document overflow');
  for(const row of document.querySelectorAll('.history-row')){
   if(row.scrollWidth>row.clientWidth+1||row.scrollHeight>row.clientHeight+1)errors.push('card overflow');
   for(const el of row.querySelectorAll('.history-info,.history-heading,.history-resources,.history-side,.history-summary,.history-status,.history-actions,button'))if(el.getClientRects().length&&!inside(rect(el),rect(row)))errors.push('outside card '+el.className);
   const buttons=[...row.querySelectorAll('.history-actions button')].map(rect);
   if(buttons.some(b=>Math.abs(b.top-buttons[0].top)>1))errors.push('split action row');
   for(let i=1;i<buttons.length;i++){if(buttons[i].left<buttons[i-1].right-.5)errors.push('target overlap');const gap=buttons[i].left+(buttons[i].width-28)/2-(buttons[i-1].right-(buttons[i-1].width-28)/2);if(gap<7.5)errors.push('visual gap');}
   const group=rect(row.querySelector('.history-actions')),line=rect(row.querySelector(innerWidth<=679?'.history-summary':'.history-state-line'));
   if(group.left<line.right&&group.top-line.bottom<(innerWidth<=679?3.5:7.5))errors.push('action top gap');if(rect(row).bottom-group.bottom<11.5)errors.push('bottom padding');
  }return errors;
 }''')

def close_geometry(page,dialog):
 close=dialog.locator('.dialog-close');expect(close).to_have_count(1)
 assert close.inner_text().strip()=='',close.inner_text();assert close.locator('svg').count()==1
 assert close.get_attribute('aria-label').startswith('关闭')
 box=close.bounding_box();outer=dialog.bounding_box();assert box and outer
 minimum=48
 assert box['width']>=minimum-1 and box['height']>=minimum-1,(minimum,box)
 assert abs(box['width']-box['height'])<1,box
 assert close.locator('svg').evaluate('e=>e.getBoundingClientRect().width')==16
 assert close.evaluate('e=>getComputedStyle(e).borderWidth')=='0px'
 assert abs(outer['x']+outer['width']-box['x']-box['width'])<=2
 assert abs(box['y']-outer['y'])<=2
 assert outer['x']<=box['x'] and box['x']+box['width']<=outer['x']+outer['width']+1
 # Set the starting point, then acquire the close control through real keyboard
 # traversal. Script focus after Tab can inherit pointer focus heuristics in Firefox.
 close.focus();page.keyboard.press('Shift+Tab');page.keyboard.press('Tab')
 assert close.evaluate('e=>document.activeElement===e&&e.matches(":focus-visible")'),close.evaluate('e=>({active:document.activeElement?.outerHTML,visible:e.matches(":focus-visible"),outline:getComputedStyle(e).outline})')
 return close

with sync_playwright() as pw:
 browser=getattr(pw,ENGINE).launch()
 try:
  for edition in ('site','web'):
   state.update(rows=json.loads(json.dumps(ROWS)),loaded=[],downloads=[],deleted=[],controls=[])
   server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime'/edition)));Thread(target=server.serve_forever,daemon=True).start()
   page=browser.new_page(viewport={'width':375,'height':812},has_touch=True,accept_downloads=True);page.context.tracing.start(screenshots=True,snapshots=True,sources=True);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   try:
    page.goto('http://127.0.0.1:'+str(server.server_port)+'/');page.wait_for_function("typeof S!=='undefined'&&!!S.overviewZoom&&!!$('warmupCurve').onclick")
    if edition=='site':
     # Seed synthetic records through the real IndexedDB schema; keep original bridge/API.
     page.evaluate('''async rows=>{const db=await new Promise((resolve,reject)=>{const request=indexedDB.open('FluxScope-browser');request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error)});
      await new Promise((resolve,reject)=>{const tx=db.transaction('runs','readwrite');tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);for(const row of rows)tx.objectStore('runs').put({id:row.id,status:row.status,summary:row.summary,request:{dataset_id:row.dataset_id,model:{id:'fixture',name:row.model,features:['V'],outputs:[{id:'prediction',label:'输出值',unit:'W',factor:1}]},mapping:{V:'V'},warmup:0},runtime:{total:2},remote_source:{model:row.model,dataset:row.dataset_id},points:[0,1].map(i=>({row:i,prediction:i,truth:i,features:[i]}))})});db.close();}''',ROWS)
    page.evaluate('''()=>{window.fixtureCalls=[];const original=window.fetch;window.fetch=(input,init)=>{const url=new URL(typeof input==='string'?input:input.url,location.href);if(url.pathname.startsWith('/api/'))fixtureCalls.push({path:url.pathname,query:url.search,body:typeof init?.body==='string'?JSON.parse(init.body):null});return original(input,init)}}''')
    archive(page)
    for theme in ('light','dark'):
     page.evaluate('(t)=>document.documentElement.dataset.theme=t',theme)
     for width in (320,375,680,768,1024,1440):
      page.get_by_role('button',name='卡片',exact=True).click()
      page.set_viewport_size({'width':width,'height':900});page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
      assert not geometry(page),(edition,theme,width,geometry(page))
      refresh=page.locator('#refreshHistory');assert refresh.evaluate('e=>getComputedStyle(e,"::before").borderRadius')=='50%'
      assert '8.5' in refresh.locator('path').get_attribute('d')
      # Actual held mouse and touch release must not paint a target-sized halo.
      refresh.scroll_into_view_if_needed();box=refresh.bounding_box();x=box['x']+box['width']/2;y=box['y']+box['height']/2
      page.mouse.move(x,y);page.mouse.down()
      assert refresh.evaluate("e=>[e,e.querySelector('svg')].every(n=>getComputedStyle(n).outlineStyle==='none')&&getComputedStyle(e,'::before').outlineStyle==='none'&&getComputedStyle(e).boxShadow==='none'")
      page.mouse.up();refresh.tap()
      assert refresh.evaluate("e=>document.documentElement.dataset.inputModality==='pointer'&&getComputedStyle(e).outlineStyle==='none'&&getComputedStyle(e.querySelector('svg')).outlineStyle==='none'")

      if width<=375:assert page.locator('[data-run-details="'+RUN+'"]').evaluate('e=>e.closest(".history-row").getBoundingClientRect().height')<=185
      for attribute,label in [('data-load-run','查看曲线'),('data-run-report','下载报告'),('data-delete-run','删除'),('data-run-details','运行详情')]:
       button=page.locator('['+attribute+'="'+RUN+'"]');assert button.inner_text().strip()=='' and button.get_attribute('aria-label')==label and button.locator('svg').count()==1
       box=button.bounding_box();assert min(box['width'],box['height'])>=43,(width,label,box)
       assert button.locator('svg').evaluate('e=>e.getBoundingClientRect().width')==16
       assert button.evaluate('e=>getComputedStyle(e,"::before").width')=='28px'
       assert button.evaluate('e=>getComputedStyle(e,"::before").height')=='28px'
      card_height=page.locator('.history-row').first.bounding_box()['height']
      page.get_by_role('button',name='列表',exact=True).click();assert not geometry(page),(edition,width,geometry(page))
      if width<=375:assert card_height-page.locator('.history-row').first.bounding_box()['height']>=30
      page.get_by_role('button',name='卡片',exact=True).click()
      page.locator('[data-run-details="'+RUN+'"]').click();dialog=page.locator('#historyDetailsDialog');expect(dialog).to_be_visible()
      assert MODEL in dialog.inner_text() and DATA in dialog.inner_text() and RUN in dialog.inner_text()
      close=close_geometry(page,dialog);close.click();expect(dialog).not_to_be_visible()
      page.locator('[data-run-details="'+RUN+'"]').click();page.keyboard.press('Escape');expect(dialog).not_to_be_visible()
      if (theme,width) in (('light',1440),('light',320),('dark',375)):page.screenshot(path=str(OUT/f'{edition}-{theme}-{width}.png'),full_page=True)
      results.append({'edition':edition,'theme':theme,'width':width,'archive_geometry':'PASS','details_full_original_values':'PASS','close_and_escape':'PASS'})
    page.evaluate("document.documentElement.style.zoom='2'");page.set_viewport_size({'width':1440,'height':1000});assert not geometry(page),geometry(page)
    page.screenshot(path=str(OUT/f'{edition}-zoom200.png'),full_page=True);page.evaluate("document.documentElement.style.zoom=''")
    # Actual history operations keep the original id and preserve confirmation semantics.
    page.set_viewport_size({'width':1440,'height':900});page.locator('[data-run-report="'+RUN+'"]').click()
    page.wait_for_function("document.getElementById('toast').textContent.includes('report.html')")
    calls=page.evaluate('fixtureCalls');assert any(c['path']=='/api/download' and parse_qs(c['query'].lstrip('?'))['path']==['runs/'+RUN+'/report.html'] for c in calls)
    page.once('dialog',lambda d:d.dismiss());page.locator('[data-delete-run="'+RUN+'"]').click();assert not page.evaluate('fixtureCalls.some(c=>c.path==="/api/delete-run")');expect(page.locator('.history-row')).to_have_count(3)
    page.once('dialog',lambda d:d.accept());page.locator('[data-delete-run="'+RUN+'"]').click();expect(page.locator('.history-row')).to_have_count(2);assert page.evaluate('fixtureCalls.filter(c=>c.path==="/api/delete-run").map(c=>c.body.id)')==[RUN]
    page.locator('[data-load-run="'+ROWS[1]['id']+'"]').click();page.wait_for_function('S.points.length===2');assert page.evaluate('S.run')==ROWS[1]['id']
    # Open real visible entries; close, reopen, Escape; old queued close must not close the next dialog.
    for trigger,ident in (('#openAdvanced','#advancedDialog'),('#openResults','#resultsDialog'),('#experimentToolsOpen','#experimentTools')):
     click_control(page,trigger);dialog=page.locator(ident);expect(dialog).to_be_visible();close_geometry(page,dialog)
     page.screenshot(path=str(OUT/f'{edition}-{ident[1:]}.png'),full_page=True)
     dialog.locator('.dialog-close').click();expect(dialog).not_to_be_visible()
     click_control(page,trigger);page.keyboard.press('Escape');expect(dialog).not_to_be_visible()
    # X on the explicit stop confirmation means cancel; it must not submit stop.
    page.evaluate("S.active=true;S.run='synthetic-active';$('stopBtn').disabled=false");click_control(page,'#stopBtn');dialog=page.locator('#endRunDialog');expect(dialog).to_be_visible();close_geometry(page,dialog).click();expect(dialog).not_to_be_visible();assert not page.evaluate('fixtureCalls.some(c=>c.path==="/api/control")');page.evaluate('S.active=false')
    page.set_viewport_size({'width':375,'height':812});page.get_by_role('button',name='更多',exact=True).click();dialog=page.get_by_role('dialog',name='更多操作',exact=True);close_geometry(page,dialog);page.screenshot(path=str(OUT/f'{edition}-mobile-more.png'));dialog.locator('.dialog-close').click();expect(dialog).not_to_be_visible()
    if edition=='web':
     page.set_viewport_size({'width':1440,'height':900});click_control(page,'[data-tab="history"]');expect(page.locator('.history-row')).to_have_count(2)
     # Observe completion by delegating the original API, without changing returned data.
     page.evaluate('''()=>{let count=0;const original=api;window.oldArchiveConsumed=false;api=async(...args)=>{const order=args[0]==='/api/history'?++count:0;try{return await original(...args)}finally{if(order===1)setTimeout(()=>oldArchiveConsumed=true,0)}}}''')
     held=[];requests=[];newest=dict(ROWS[0],id='RUN_newest_fixture',model='最新请求的原始模型名称')
     def delayed(route):
      requests.append(route)
      if len(requests)==1:held.append(route)
      else:route.fulfill(json=[newest])
     page.route('**/api/history',delayed)
     page.locator('#refreshHistory').click();expect(page.locator('#refreshHistory')).to_have_attribute('aria-busy','true')
     click_control(page,'[data-tab="assets"]');click_control(page,'[data-tab="history"]')
     expect(page.locator('[data-run-details="RUN_newest_fixture"]')).to_be_visible();assert len(held)==1
     held[0].fulfill(json=ROWS);page.wait_for_function('oldArchiveConsumed===true');expect(page.locator('.history-row')).to_have_count(1)
     page.locator('[data-run-details="RUN_newest_fixture"]').click();expect(page.locator('#historyDetailsDialog')).to_contain_text('最新请求的原始模型名称');page.locator('#closeHistoryDetails').click()
     results.append({'edition':edition,'old_archive_response':'PASS: latest visible record and details identity preserved'})
     # Representative native history limit, with more targets than a card preview.
     output_specs=[{'id':'target'+str(i),'label':'目标'+str(i)+'无空格长名称'*8} for i in range(30)]
     metrics={o['id']:{'RMSE':i+.123456789,'MAE':i/10} for i,o in enumerate(output_specs)}
     stress=[dict(ROWS[i%3],id='RUN_stress_fixture_'+str(i),summary={'outputs':output_specs,'target_metrics':metrics}) for i in range(100)]
     page.route('**/api/history',lambda route:route.fulfill(json=stress))
     page.evaluate('window.archiveMeasureStart=performance.now()');page.locator('#refreshHistory').click();expect(page.locator('.history-row')).to_have_count(100);assert not geometry(page),geometry(page)
     assert '另28个目标' in page.locator('.history-summary').first.inner_text()
     page.locator('[data-run-details]').first.click();dialog=page.locator('#historyDetailsDialog');expect(dialog).to_contain_text(output_specs[-1]['label']);expect(dialog).to_contain_text('29.123456789');dialog.locator('.dialog-close').click()
     results.append({'edition':edition,'history_cards':100,'targets_each':30,'all_metrics_in_details':True,'observed_render_and_detail_ms':page.evaluate('performance.now()-archiveMeasureStart'),'scope':'synthetic archive HTTP round trip + render + detail interactions; not inference'})
    # New controls are exercised through actual task entries, without importing or running a model.
    page.set_viewport_size({'width':1440,'height':900})
    theme=page.locator('#themeToggle');assert theme.locator('svg').count()==1
    old=page.evaluate('document.documentElement.dataset.theme');click_control(page,'#themeToggle')
    assert page.evaluate('document.documentElement.dataset.theme')!=old
    assert theme.get_attribute('data-action-icon') in ('sun','moon');click_control(page,'#themeToggle')
    for width in (375,1440):
     page.set_viewport_size({'width':width,'height':900});click_control(page,'[data-tab="assets"]')
     page.locator('#importDataFile').set_input_files([{'name':'数据文件长名称_1.csv','mimeType':'text/csv','buffer':b'V,y\n1,2\n'},{'name':'data_2.csv','mimeType':'text/csv','buffer':b'V,y\n3,4\n'}])
     expect(page.locator('#dataQueue li')).to_have_count(2)
     remove=page.locator('#dataQueue button').first;assert remove.inner_text().strip()=='' and remove.locator('svg').count()==1
     box=remove.bounding_box();assert min(box['width'],box['height'])>=43
     remove.click();expect(page.locator('#dataQueue li')).to_have_count(1);expect(page.locator('#dataQueue')).to_contain_text('data_2.csv')
     page.locator('#dataQueue button').click();expect(page.locator('#dataQueue li')).to_have_count(0)
     picker=page.locator('#pickDataFile');assert picker.inner_text()=='选择文件' and picker.locator('svg').count()==1
     with page.expect_file_chooser() as chooser:picker.click()
     assert chooser.value.is_multiple(),'Original multi-file picker contract changed'
     if edition=='web':
      page.locator('#newImportDefinition').click();add=page.locator('#addOutput');assert add.locator('svg').count()==1 and add.inner_text()=='添加输出'
      before=page.locator('#outputRows .output-row').count();add.click();expect(page.locator('#outputRows .output-row')).to_have_count(before+1)
      assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
      box=page.locator('#outputRows .output-row button').last.bounding_box();assert min(box['width'],box['height'])>=43
      page.locator('#outputRows .output-row button').last.click();expect(page.locator('#outputRows .output-row')).to_have_count(before)
     else:expect(page.locator('#newImportDefinition')).to_be_disabled()
     assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
     page.screenshot(path=str(OUT/f'{edition}-imports-{width}.png'),full_page=True)
     if width==375:page.get_by_role('button',name='更多',exact=True).click()
     page.get_by_role('button',name='实验工具',exact=True).click();dialog=page.locator('#experimentTools');expect(dialog).to_be_visible()
     present=page.get_by_role('button',name='展示观测台',exact=True);assert present.locator('svg').count()==1;present.click()
     expect(page.locator('body')).to_have_class(__import__('re').compile('.*presentation-mode.*'))
     page.get_by_role('button',name='退出展示',exact=True).click();assert not page.locator('body').evaluate('e=>e.classList.contains("presentation-mode")')
    # Fresh parameter entry, actual groups and import navigation; preserve nodes
    # and current values across mobile -> desktop -> mobile.
    page.set_viewport_size({'width':375,'height':812});click_control(page,'[data-tab="studio"]')
    page.get_by_role('button',name='参数',exact=True).click();params=page.get_by_role('dialog',name='参数与连接',exact=True)
    groups=params.get_by_role('group',name='参数分组');groups.get_by_role('button',name='模型',exact=True).click()
    expect(page.locator('#modelSelect')).to_be_visible();expect(page.locator('#weightSelect')).to_be_visible()
    groups.get_by_role('button',name='数据',exact=True).click();expect(page.locator('#dataSelect')).to_be_visible()
    page.locator('#chooseLocalData').click();expect(params).not_to_be_visible();expect(page.locator('body')).to_have_attribute('data-page','assets')
    click_control(page,'[data-tab="studio"]');page.get_by_role('button',name='参数',exact=True).click()
    groups.get_by_role('button',name='设置',exact=True).click();page.locator('#inputKind').select_option('normalized')
    expect(page.locator('#openAdvanced')).to_be_visible();page.locator('#openAdvanced').click();expect(page.locator('#advancedDialog')).to_be_visible();page.locator('#closeAdvanced').click();page.locator('#inputKind').select_option('raw')
    page.evaluate('window.fixtureModelNode=document.getElementById("modelSelect")')
    page.set_viewport_size({'width':1440,'height':900});expect(page.locator('#inputKind')).to_have_value('raw');expect(page.locator('#modelSelect')).not_to_be_visible()
    reveal_control(page,'#inputKind').select_option('normalized');reveal_control(page,'#modelSelect');expect(page.locator('#modelSelect')).to_be_visible();expect(page.locator('#dataSelect')).to_be_visible();assert page.evaluate('fixtureModelNode===document.getElementById("modelSelect")');page.locator('#inputKind').select_option('raw')
    page.set_viewport_size({'width':375,'height':812});page.get_by_role('button',name='参数',exact=True).click();groups.get_by_role('button',name='设置',exact=True).click();expect(page.locator('#inputKind')).to_have_value('raw');params.get_by_role('button',name='关闭',exact=True).click()
    results.append({'edition':edition,'theme_pointer_toggle':'PASS','real_multi_file_picker_remove_reselect':'PASS','output_add_remove':'PASS' if edition=='web' else 'N/A: browser model definitions remain read-only','presentation_enter_exit':'PASS','widths':[375,1440]})
    assert not errors,errors
   except BaseException:
    page.screenshot(path=str(OUT/f'{edition}-failure.png'),full_page=True);(OUT/f'{edition}-failure.json').write_text(json.dumps({'url':page.url,'errors':errors,'geometry':geometry(page)},ensure_ascii=False),encoding='utf-8');page.context.tracing.stop(path=str(OUT/f'{edition}-failure-trace.zip'));raise
   finally:page.close();server.shutdown();server.server_close()
 finally:browser.close()
(OUT/'result.json').write_text(json.dumps({'engine':ENGINE,'synthetic_http_fixture':True,'results':results,'hardware_tested':False},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS '+ENGINE+': actual archive layout, full names, actions, dialog X/Escape and cancellation; 6 widths, 2 themes, 200% zoom, both editions')
