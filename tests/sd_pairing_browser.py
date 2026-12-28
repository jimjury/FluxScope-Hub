"""Actual observatory/SD controls; synthetic catalog only, no physical SD or model execution."""
import hashlib,json,os,time
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
BROWSER=os.environ.get('FLUX_SD_BROWSER','chromium')
OUT=ROOT/'reports/sd-pairing'/BROWSER;OUT.mkdir(parents=True,exist_ok=True)
state={'reads':0,'ambiguous':False,'fail':False,'delay':0}
def resource(ident,kind,experiment,task='soc'):
 meta={'task_profile':task,'experiment_id':experiment,'dataset':'domain-'+experiment,'dataset_name':'数据集 '+experiment,'temperature':'25','condition':'HWFET'}
 if kind=='model':meta.update(collection='训练实验组',model_name='GRU · V / I')
 return {'id':task+'-'+ident,'name':'跨材料迁移 原始实验名称 源材料到目标材料 特征输入及原训练编号 '+ident+' 长名称'*5,'kind':kind,'path':('models/' if kind=='model' else 'datasets/')+task+'-'+ident+('.flux.json' if kind=='model' else '.csv'),'bytes':128,'sha256':'a'*64,'metadata':meta,**({'input_kind':'normalized'} if kind=='dataset' else {})}
def resources(task):
 rows=[resource('da','dataset','a',task),resource('db','dataset','b',task),resource('dc','dataset','c',task),resource('wa','model','a',task),resource('wb','model','b',task)]
 raw=resource('raw','dataset','raw-only',task);raw['input_kind']='raw'
 if task=='soc':rows.append(raw)
 if state['ambiguous']:rows.append(resource('wa2','model','a',task))
 return rows
class Handler(SimpleHTTPRequestHandler):
 def translate_path(self,path):
  path=urlsplit(path).path
  if path.startswith('/fluxscope/'):return str(ROOT/'runtime/site'/path[len('/fluxscope/'):])
  return super().translate_path(path)
 def send(self,status,body):
  if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
  self.send_response(status);self.send_header('Content-Length',str(len(body)));self.end_headers()
  try:self.wfile.write(body)
  except (BrokenPipeError,ConnectionResetError):pass
 def do_GET(self):
  q=urlsplit(self.path)
  if q.path=='/api/sd/status':return self.send(200,{'mounted':True,'busy':False})
  if q.path=='/api/sd/catalog':
   if state['delay']:time.sleep(state['delay'])
   if state['fail']:return self.send(503,b'SD_READ')
   key=parse_qs(q.query).get('catalog',[''])[0]
   if key and key not in ('soc','soh'):return self.send(404,b'SD_CATALOG_MISSING')
   if key:return self.send(200,{'format':'fluxscope.sd.v1','generation':1,'resources':resources(key)})
   return self.send(200,{'format':'fluxscope.sd.v1','generation':1,'resources':resources('soc')[:1],'catalogs':[{'id':t,'kind':'model','group':'训练实验组','task_profile':t,'path':'catalogs/'+t+'/manifest.json','bytes':128,'sha256':'a'*64} for t in ('soc','soh')]})
  if q.path=='/api/sd/blob':state['reads']+=1;return self.send(500,b'Unexpected asset download')
  super().do_GET()
 def do_POST(self):
  if self.path=='/api/sd/remount':return self.send(200,{'mounted':True})
  self.send(404,b'Unexpected action')
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
results=[]
try:
 with sync_playwright() as pw:
  options={}
  if os.environ.get('FLUX_TEST_BROWSER_PATH'):options['executable_path']=os.environ['FLUX_TEST_BROWSER_PATH']
  browser=getattr(pw,BROWSER).launch(**options)
  for task in ('soc','soh'):
   state.update(ambiguous=False,fail=False,delay=0)
   page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/'+('?profile=soh' if task=='soh' else ''))
   page.wait_for_selector('#sdOpen',state='attached');click_control(page,'#sdOpen');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false')
   assert not page.is_checked('#sdIndependent')
   assert page.is_enabled('#sdData'),{'status':page.inner_text('#sdStatus'),'errors':errors}
   assert page.evaluate("async()=>{const r=await fetch(new URL('/api/sd/catalog?catalog=unknown',location.href).href);return r.status}")==404
   # Every expectation names the fixture's original experiment identity, not the implementation output.
   page.select_option('#sdData',task+'-da');expect(page.locator('#sdModel')).to_have_value(task+'-wa')
   page.select_option('#sdData',task+'-db');expect(page.locator('#sdModel')).to_have_value(task+'-wb')
   page.locator('#sdIndependent').focus();page.keyboard.press('Space');expect(page.locator('#sdIndependent')).to_be_checked()
   page.keyboard.press('Space');expect(page.locator('#sdIndependent')).not_to_be_checked();expect(page.locator('#sdModel')).to_have_value(task+'-wb')
   page.select_option('#sdDatasetGroup','数据集 a');expect(page.locator('#sdData')).to_have_value(task+'-da');expect(page.locator('#sdModel')).to_have_value(task+'-wa')
   results.append({'task':task,'test':'data and directory forward association','status':'passed'})
   page.select_option('#sdModel',task+'-wb');expect(page.locator('#sdData')).to_have_value(task+'-db');expect(page.locator('#sdDatasetGroup')).to_have_value('数据集 b')
   page.select_option('#sdData','');expect(page.locator('#sdModel')).to_have_value(task+'-wb')
   page.select_option('#sdModel',task+'-wa');expect(page.locator('#sdData')).to_have_value(task+'-da')
   results.append({'task':task,'test':'reverse association updates visible data filters','status':'passed'})
   if task=='soc':
    page.select_option('#sdDatasetGroup','数据集 raw-only');expect(page.locator('#sdData')).to_have_value('');expect(page.locator('#sdModel')).to_have_value('');expect(page.locator('#sdDatasetGroup')).to_have_value('数据集 raw-only')
    page.select_option('#sdDatasetGroup','数据集 a');expect(page.locator('#sdModel')).to_have_value(task+'-wa')
    results.append({'task':task,'test':'empty filtered data cannot restore old weight or reverse user filters','status':'passed'})
   page.select_option('#sdDatasetGroup','数据集 c');expect(page.locator('#sdModel')).to_have_value('');expect(page.locator('#sdPairStatus')).to_contain_text('未找到')
   page.locator('#sdIndependent').check();page.select_option('#sdModel',task+'-wb');expect(page.locator('#sdData')).to_have_value(task+'-dc')
   page.locator('#sdIndependent').uncheck();expect(page.locator('#sdModel')).to_have_value('');expect(page.locator('#sdData')).to_have_value(task+'-dc')
   results.append({'task':task,'test':'no match clears stale model; explicit independent choice; explicit return to pairing','status':'passed'})
   state['ambiguous']=True;page.select_option('#sdModel',task+'-wb')
   page.click('#sdRefresh');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false')
   page.select_option('#sdDatasetGroup','数据集 a');expect(page.locator('#sdModel')).to_have_value('');expect(page.locator('#sdPairStatus')).to_contain_text('2 个对应权重')
   page.select_option('#sdModel',task+'-wa2');expect(page.locator('#sdData')).to_have_value(task+'-da')
   page.click('#sdRefresh');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false');expect(page.locator('#sdModel')).to_have_value(task+'-wa2')
   page.click('#sdClose');page.wait_for_function("!history.state?.fluxscopeNavigation?.dialogs?.includes('sdDialog')");click_control(page,'#sdOpen');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false');expect(page.locator('#sdModel')).to_have_value(task+'-wa2')
   results.append({'task':task,'test':'ambiguity does not choose first; valid explicit choice survives refresh/reopen','status':'passed'})
   # Pure observation must not read blobs. Both empty and either role remain meaningful.
   page.select_option('#sdModel','');expect(page.locator('#sdLoad')).to_be_enabled()
   page.click('#sdRefresh');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false');expect(page.locator('#sdModel')).to_have_value('');expect(page.locator('#sdData')).to_have_value(task+'-da')
   page.select_option('#sdData','');expect(page.locator('#sdLoad')).to_be_disabled()
   page.click('#sdRefresh');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false');expect(page.locator('#sdLoad')).to_be_disabled()
   page.select_option('#sdModel',task+'-wb');page.select_option('#sdData','');expect(page.locator('#sdLoad')).to_be_enabled()
   page.click('#sdRefresh');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false');expect(page.locator('#sdData')).to_have_value('');expect(page.locator('#sdModel')).to_have_value(task+'-wb')
   assert state['reads']==0
   results.append({'task':task,'test':'data-only/model-only/empty and no automatic downloads','status':'passed'})
   state['fail']=True;page.click('#sdRefresh');expect(page.locator('#sdStatus')).to_contain_text('读取失败');expect(page.locator('#sdLoad')).to_be_disabled()
   state['fail']=False;page.click('#sdRemount');expect(page.locator('#sdDialog')).to_have_attribute('aria-busy','false');page.select_option('#sdDatasetGroup','数据集 b');expect(page.locator('#sdModel')).to_have_value(task+'-wb')
   results.append({'task':task,'test':'catalog failure cannot load stale resources; explicit retry recovers','status':'passed'})
   for width in (320,375,680,768,1024,1440):
    page.set_viewport_size({'width':width,'height':900})
    page.locator('#sdResourceDetails summary').click()
    expect(page.locator('#sdSelectedDataName')).to_have_text('测试序列：'+resource('db','dataset','b',task)['name'])
    expect(page.locator('#sdSelectedModelName')).to_have_text('模型权重：'+resource('wb','model','b',task)['name'])
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    assert page.locator('#sdDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    close=page.locator('#sdClose');assert close.inner_text().strip()=='' and close.get_attribute('aria-label')=='关闭' and close.locator('svg').count()==1
    box=close.bounding_box();assert abs(box['width']-box['height'])<1 and min(box['width'],box['height'])>=47
    assert page.locator('#sdSelectedDataName,#sdSelectedModelName').evaluate_all('es=>es.every(e=>e.scrollWidth<=e.clientWidth+1)')
    assert page.locator('label[for="sdIndependent"]').evaluate('e=>e.getBoundingClientRect().height>=44')
    assert page.locator('#sdIndependent').evaluate('e=>e.labels.length===1')
    for selector in ('#sdData','#sdModel'):
     assert page.locator(selector).evaluate('e=>e.getBoundingClientRect().height>=44&&parseFloat(getComputedStyle(e).fontSize)>=16')
    if width in (375,1440):page.screenshot(path=str(OUT/f'{task}-{width}.png'))
    page.locator('#sdResourceDetails summary').click()
   page.evaluate("document.documentElement.style.zoom='2'");assert page.locator('#sdDialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1');page.evaluate("document.documentElement.style.zoom='1'")
   # The SOH adapter replaces the original panel. An earlier responsive listener
   # must not resurrect SOC controls or duplicate IDs on a later breakpoint.
   if task=='soh':
    page.click('#sdClose');page.wait_for_function("!history.state?.fluxscopeNavigation?.dialogs?.includes('sdDialog')");selected=page.locator('#weightSelect').input_value()
    for width in (375,1440,375,1440):
     page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(60)
     expect(page.locator('#weightSelect')).to_have_count(1);expect(page.locator('#sohMode')).to_have_count(1);expect(page.locator('#collectionSelect')).to_have_count(1);expect(page.locator('#weightSelect')).to_have_value(selected)
   # Exercise a fresh narrow-screen entry, rather than only resizing the desktop dialog.
   page.close();mobile=browser.new_page(viewport={'width':375,'height':812})
   mobile.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/'+('?profile=soh' if task=='soh' else ''));mobile.wait_for_selector('#sdOpen',state='attached');click_control(mobile,'#sdOpen');expect(mobile.locator('#sdDialog')).to_have_attribute('aria-busy','false')
   mobile.select_option('#sdData',task+'-db');expect(mobile.locator('#sdModel')).to_have_value(task+'-wb');mobile.close()
   assert not errors,errors
   results.append({'task':task,'test':'all widths, long original names, 200% zoom, fresh mobile SD entry','status':'passed'})
  browser.close()
finally:server.shutdown()
(OUT/'result.json').write_text(json.dumps({'environment':'Actual browser and original observatory; synthetic SD HTTP only; no physical hardware/inference','cases':results,'blob_downloads':state['reads']},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS:',BROWSER,len(results),'SD pairing behavior groups')
