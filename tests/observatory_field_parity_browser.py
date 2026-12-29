"""SOH controls and large mobile content panels; public constructed CNN/SD HTTP only."""
import json,os,sys
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tests'))
import soh_workspace_browser as host
from ui_navigation_support import click_control,reveal_control
ENGINE=os.environ.get('FLUX_TEST_ENGINE') or os.environ.get('FLUX_BROWSER','chromium')
OUT=ROOT/'reports/observatory-field'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
server=ThreadingHTTPServer(('127.0.0.1',0),host.Handler);Thread(target=server.serve_forever,daemon=True).start()
BASE=f'http://127.0.0.1:{server.server_port}/fluxscope/?profile=soh';errors=[];checks=[]

def ready(page):
 page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(BASE);page.wait_for_function('!!document.body.dataset.workbenchLayout&&!!window.sohProfile?.state.workspaceReady')

def close(page,dialog):
 dialog.locator('.dialog-close').first.click()
 page.wait_for_function('!document.querySelector("dialog[open]")&&!history.state?.fluxscopeNavigation?.dialogs?.length')

def large(page,dialog):
 expect(dialog).to_be_visible()
 page.wait_for_function('(id)=>{const e=document.getElementById(id),z=parseFloat(getComputedStyle(document.documentElement).zoom)||1;return e&&e.getBoundingClientRect().height>=Math.min(innerHeight,window.visualViewport?.height||innerHeight)-24*z-3}',arg=dialog.get_attribute('id'))
 box=dialog.bounding_box();zoom=page.evaluate('parseFloat(getComputedStyle(document.documentElement).zoom)||1')
 available=page.evaluate('Math.min(innerHeight,window.visualViewport?.height||innerHeight)')
 assert abs(box['height']-(available-24*zoom))<=3,(box,available,zoom)
 assert box['y']>=-1 and box['y']+box['height']<=available+1,(box,available)
 assert box['x']>=-1 and box['x']+box['width']<=page.viewport_size['width']+1,box
 assert dialog.evaluate('e=>e.scrollWidth<=e.clientWidth+1')

try:
 with sync_playwright() as pw:
  browser=getattr(pw,ENGINE).launch();page=browser.new_page(viewport={'width':1440,'height':1000});ready(page)
  for ident in ['taskProfile','collectionSelect','modelSelect','weightSelect','dataSelect','sohMode','sohSubset','sohExport','remoteRunPicker','remoteRunSource','inputKind','sdOpen']:
   expect(page.locator('#'+ident)).to_have_count(1)
  for group in page.locator('.config-panel>.preview-disclosure').all():
   group.evaluate('e=>e.open=false');summary=group.locator(':scope>summary');before=summary.evaluate('e=>getComputedStyle(e,"::after").transform');summary.click()
   page.wait_for_function('(e)=>{const t=getComputedStyle(e,"::after").transform;return t!=="none"&&Math.abs(new DOMMatrix(t).m11)<.05}',arg=summary.element_handle())
   after=summary.evaluate('e=>getComputedStyle(e,"::after").transform');assert after!=before,(before,after)
   assert group.locator(':scope>:not(summary)').evaluate_all('nodes=>nodes.some(e=>e.getBoundingClientRect().height>0)')
  source=page.locator('.preview-source-group');expect(source.locator('#remoteRunSelect')).to_be_visible();expect(source.locator('#inputKind')).to_be_visible()
  expect(page.locator('#remoteDelete')).to_be_disabled();expect(page.locator('#remoteLocal')).to_be_disabled()
  expect(page.locator('#connection')).to_contain_text('浏览器推理')
  expect(page.locator('#collectionSelect option[value="SD 卡"]')).to_have_count(1)
  click_control(page,'#sdOpen');expect(page.locator('#sdEject')).to_be_enabled();page.locator('#sdEject').click();expect(page.locator('#sdStatus')).to_contain_text('SD 卡已弹出');close(page,page.locator('#sdDialog'));mounts=host.state['mounts']
  before=page.evaluate('({weight:sohProfile.state.weight.id,selected:[...sohProfile.state.selected]})')
  page.select_option('#collectionSelect','SD 卡');expect(page.locator('#sdDialog')).to_be_visible();close(page,page.locator('#sdDialog'))
  assert page.evaluate('({weight:sohProfile.state.weight.id,selected:[...sohProfile.state.selected]})')==before
  assert host.state['mounts']==mounts,'Selecting the SD entry after explicit eject must not implicitly remount'
  checks.append('All SOH original controls, nonempty source group, browser engine label, state locks and SD entry without remount or lost selection')
  page.select_option('#sohMode','multi');expect(page.locator('#sohSubset')).to_be_visible()
  assert page.locator('#sohSubset input').count()==len(host.PACKET['display_groups'])
  for element in page.locator('#sohSubset input').all():
   if element.input_value() not in ['1','3']:element.uncheck()
  assert page.evaluate('S.taskController.capture().group_selection')==['1','3']
  page.locator('#startBtn').click();page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===18',timeout=30000)
  info=page.evaluate('api("/api/run?id="+S.run)');assert info['summary']['processed']==18
  assert set(info['summary']['group_metrics'])=={'1','3'} and {str(p['group']) for p in info['points']}=={'1','3'}
  assert all(abs(p['prediction']-80)<1e-4 for p in info['points'])
  saved=page.evaluate('JSON.stringify({points:S.points,summary:S.summary,selection:[...sohProfile.state.selected]})')
  reveal_control(page,'#inputKind').select_option('raw');expect(page.locator('#statsDialog')).to_be_visible()
  assert page.locator('#statsContent canvas').count()==len(host.PACKET['features']);close(page,page.locator('#statsDialog'))
  assert page.evaluate('JSON.stringify({points:S.points,summary:S.summary,selection:[...sohProfile.state.selected]})')==saved
  page.locator('#plotMore').click();assert page.locator('#plotExtras .symbol-button').evaluate_all('nodes=>nodes.every(e=>getComputedStyle(e,"::before").content==="none")');page.locator('#plotMore').click()
  checks.append('Actual two-selected-group CNN executes exactly18 predictions at independently known80; raw feature views and plot tools retain data')
  page.close()
  for fallback in [False,True]:
   context=browser.new_context(viewport={'width':360,'height':740},has_touch=True,device_scale_factor=3)
   if fallback:context.add_init_script("Object.defineProperty(window,'visualViewport',{configurable:true,value:undefined})")
   phone=context.new_page();ready(phone)
   if not fallback:
    phone.evaluate('''()=>{window.originalHistoryBack=history.back;history.back=()=>{window.historyBackHeld=true}}''')
    phone.get_by_role('button',name='参数',exact=True).click();parameters=phone.get_by_role('dialog',name='参数与连接',exact=True)
    phone.wait_for_function('(id)=>history.state?.fluxscopeNavigation?.dialogs?.includes(id)',arg=parameters.get_attribute('id'))
    parameters.locator('.dialog-close').click();phone.wait_for_function('window.historyBackHeld===true')
    phone.get_by_role('button',name='更多',exact=True).click();menu=phone.get_by_role('dialog',name='更多操作',exact=True);expect(menu).to_be_visible()
    phone.evaluate('''()=>{history.back=window.originalHistoryBack;history.back()}''')
    phone.wait_for_function('(id)=>history.state?.fluxscopeNavigation?.dialogs?.includes(id)',arg=menu.get_attribute('id'));expect(menu).to_be_visible();close(phone,menu)
   if fallback:
    phone.evaluate('''()=>{const walk=rules=>{for(let i=rules.length-1;i>=0;i--){const r=rules[i];if(r.cssRules){walk(r.cssRules);continue;}if(!r.style)continue;for(const name of [...r.style])if(r.style.getPropertyValue(name).includes('dvh'))r.style.removeProperty(name);if(r.selectorText?.includes(':is(')){r.style.height='';r.style.maxHeight='';}}};for(const sheet of document.styleSheets){try{walk(sheet.cssRules)}catch{}}}''')
   for width,height in [(360,740),(412,850),(800,390)]:
    phone.set_viewport_size({'width':width,'height':height})
    for button,title in [('参数','参数与连接'),('更多','更多操作')]:
     phone.get_by_role('button',name=button,exact=True).click();dialog=phone.get_by_role('dialog',name=title,exact=True);large(phone,dialog)
     if width==360:phone.screenshot(path=str(OUT/f'{button}-{fallback}.png'))
     close(phone,dialog)
    click_control(phone,'#sdOpen');large(phone,phone.locator('#sdDialog'))
    if width==360:phone.screenshot(path=str(OUT/f'sd-{fallback}.png'))
    close(phone,phone.locator('#sdDialog'))
    click_control(phone,'#previewRunDetailsOpen');dialog=phone.locator('#previewRunDetails');large(phone,dialog)
    expect(dialog.locator('.performance-card')).to_be_visible();expect(dialog.locator('.residual-chart')).to_be_visible()
    if width==360:phone.screenshot(path=str(OUT/f'details-{fallback}.png'))
    close(phone,dialog);phone.get_by_role('button',name='指标',exact=True).click();expect(phone.locator('.performance-card')).to_be_visible()
    phone.get_by_role('button',name='轨迹',exact=True).click()
    if width==360:phone.screenshot(path=str(OUT/('phone-fallback.png' if fallback else 'phone-normal.png')))
   phone.set_viewport_size({'width':412,'height':740})
   for zoom in [1.5,2]:
    phone.evaluate('(z)=>document.documentElement.style.zoom=String(z)',zoom)
    phone.get_by_role('button',name='参数',exact=True).click();dialog=phone.get_by_role('dialog',name='参数与连接',exact=True);large(phone,dialog);close(phone,dialog)
   phone.evaluate('document.documentElement.style.zoom=""')
   phone.set_viewport_size({'width':1440,'height':1000});phone.wait_for_function('!document.body.classList.contains("mobile-layout")')
   assert phone.locator('#sdDialog').evaluate('e=>!e.style.height&&!e.style.minHeight')
   assert phone.locator('#remoteRunPicker').count()==1
   context.close()
  checks.append('Fresh DPR3 phone, 3sizes/landscape, absent VisualViewport and disabled advanced CSS sizing: full-height content panels, real detail contents, metrics return and desktop style restoration')
  old_weights=host.CATALOG['weights'];host.CATALOG['weights']=[]
  empty=browser.new_context(viewport={'width':1440,'height':1000});blank=empty.new_page();ready(blank)
  assert blank.evaluate('sohProfile.state.task===null');expect(blank.locator('#startBtn')).to_be_disabled()
  blank.select_option('#sohMode','multi');expect(blank.locator('#sohSubset')).to_contain_text('加载实验资源后')
  assert blank.evaluate('sohProfile.state.mode')=='multi'
  blank.select_option('#collectionSelect','SD 卡');expect(blank.locator('#sdDialog')).to_be_visible()
  blank.locator('#sdRemount').click();expect(blank.locator('#sdLoad')).to_be_enabled();blank.locator('#sdLoad').click()
  expect(blank.locator('#sdDialog')).not_to_be_visible(timeout=30000)
  assert blank.evaluate('sohProfile.state.weight.source.kind')=='sd'
  assert blank.evaluate('sohProfile.state.mode')=='multi';expect(blank.locator('#sohSubset')).to_be_visible()
  assert blank.locator('#sohSubset input:checked').count()==len(host.PACKET['display_groups'])
  assert blank.evaluate('!S.run&&!sohProfile.state.active&&sohProfile.state.received.length===0')
  host.CATALOG['weights']=old_weights;empty.close()
  checks.append('Empty SOH catalog: preselect multi, original SD identify/import, preserve multi and all real19 choices, no automatic inference')
  delayed=browser.new_context(viewport={'width':375,'height':812},has_touch=True)
  late=delayed.new_page()
  source=(ROOT/'runtime/site/sd-resources.js').read_text(encoding='utf-8')
  entry="if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();"
  assert entry in source
  late.route('**/sd-resources.js',lambda route:route.fulfill(body=source.replace(entry,'window.releaseSDForTest=start;'),content_type='text/javascript'))
  ready(late);assert late.locator('#sdOpen').count()==0
  prior=late.evaluate('({weight:sohProfile.state.weight.id,selected:[...sohProfile.state.selected]})')
  late.evaluate('releaseSDForTest()');expect(late.locator('#collectionSelect option[value="SD 卡"]')).to_have_count(1)
  assert late.locator('.preview-link-group #sdOpen').count()==1 and late.locator('#menuSDOpen').count()==1
  assert late.evaluate('({weight:sohProfile.state.weight.id,selected:[...sohProfile.state.selected]})')==prior
  click_control(late,'#sdOpen');large(late,late.locator('#sdDialog'));close(late,late.locator('#sdDialog'));delayed.close()
  checks.append('Controlled late SD initialization adds original left/mobile/catalog entries exactly once without changing active SOH selection')
  assert not errors,errors;browser.close()
 (OUT/'result.json').write_text(json.dumps({'status':'PASS','engine':ENGINE,'checks':checks,'physical_device':False},ensure_ascii=False,indent=2),encoding='utf-8')
 print('PASS',ENGINE,*checks,sep='\n')
finally:server.shutdown();server.server_close()
