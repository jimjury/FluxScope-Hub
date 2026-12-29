"""Run the actual staged board entry, not just its unbundled source.

Device APIs are synthetic. Models execute in the real browser worker.
"""
import json,sys,subprocess,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from html.parser import HTMLParser
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import click_control,reveal_control
from soh_fixture import fixture

ROOT=Path(__file__).resolve().parents[1]
subprocess.run([sys.executable,str(ROOT/'tools/stage_web.py')],check=True)
STAGE=ROOT/'firmware/web_image'
class Sources(HTMLParser):
 def __init__(self):super().__init__();self.refs=[];self.inline=[];self.current=None;self.sequence=[]
 def handle_starttag(self,tag,attrs):
  attrs=dict(attrs)
  if tag=='script' and attrs.get('src'):
   name=attrs['src'].split('?')[0].removeprefix('./');self.refs.append(name);self.sequence.append(name)
  if tag=='script' and attrs.get('data-entry-source'):self.current=[attrs['data-entry-source'],''];self.sequence.append(attrs['data-entry-source'])
 def handle_data(self,data):
  if self.current:self.current[1]+=data
 def handle_endtag(self,tag):
  if tag=='script' and self.current:self.inline.append(self.current);self.current=None
source=Sources();source.feed((ROOT/'runtime/site/index.html').read_text(encoding='utf-8'))
staged=Sources();staged.feed((STAGE/'fluxscope/index.html').read_text(encoding='utf-8'))
assert len(staged.refs)<=3,staged.refs
assert sorted([name for name,_ in staged.inline]+staged.refs)==sorted(source.refs)
assert staged.sequence==source.sequence,'Original script execution order changed'
for name,text in staged.inline:assert text.strip()==(ROOT/'runtime/site'/name).read_text(encoding='utf-8').strip(),name
OUT=ROOT/'reports/staged-workbench';OUT.mkdir(parents=True,exist_ok=True);evidence={'source_scripts':len(source.refs),'remaining_external_scripts':staged.refs,'checks':[],'errors':[]}
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
 model,packet,_=fixture(groups=3);mp=Path(tmp)/'public-cnn.flux.json';dp=Path(tmp)/'public-soh.json';mp.write_text(json.dumps(model),encoding='utf-8');dp.write_text(json.dumps(packet),encoding='utf-8')
 browser=pw.chromium.launch();ctx=browser.new_context();page=ctx.new_page();page.on('pageerror',lambda e:evidence['errors'].append(str(e)))
 def route(r):
  path=urlsplit(r.request.url).path
  if path.startswith('/api/'):
   if path=='/api/device/status':return r.fulfill(json={'version':'1.2.38','device_id':'TEST','wifi':True,'brightness':25})
   if path=='/api/sd/status':return r.fulfill(json={'mounted':False,'ejected':False,'busy':False})
   return r.fulfill(json={'ok':True})
  file=STAGE/path.lstrip('/')
  if file.is_dir():file=file/'index.html'
  if not file.is_file():return r.fulfill(status=404,body='missing')
  return r.fulfill(body=file.read_bytes(),content_type={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'}.get(file.suffix,'text/plain'))
 page.route('http://staged.test/**',route)
 page.goto('http://staged.test/fluxscope/');page.wait_for_function('window.FluxWorkbenchReady&&!document.documentElement.classList.contains("workbench-loading")',timeout=30000)
 for width in [320,375,680,768,1024,1440]:
  page.set_viewport_size({'width':width,'height':960});assert page.locator('#startBtn').count()==1;assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
 evidence['checks'].append('Original staged SOC starts at six widths with all scripts retained and no horizontal overflow')
 page.set_viewport_size({'width':1440,'height':1000});click_control(page,'#chooseLocalModel')
 with page.expect_file_chooser() as chooser:page.locator('#pickModelFile').click()
 chooser.value.set_files(mp);page.locator('#importModelName').fill('Public staged CNN');page.locator('#importModelBtn').click();expect(page.locator('#importModelResult')).to_contain_text('已登记',timeout=30000)
 click_control(page,'.nav[data-tab="studio"]');reveal_control(page,'#taskProfile').select_option('soh');click_control(page,'#chooseLocalData')
 with page.expect_file_chooser() as chooser:page.locator('#pickDataFile').click()
 chooser.value.set_files(dp);page.locator('#importDataName').fill('Public staged SOH');page.locator('#importDataBtn').click();expect(page.locator('#importDataResult')).to_contain_text('已登记',timeout=30000)
 click_control(page,'.nav[data-tab="studio"]');page.wait_for_function('window.sohProfile?.state.canRun',timeout=30000);reveal_control(page,'#sohMode').select_option('multi');page.locator('#sohSubset input[value="2"]').uncheck();page.locator('#mobileSpeed').select_option('3');click_control(page,'#startBtn');page.wait_for_function('!sohProfile.state.active&&sohProfile.state.received?.length===18',timeout=45000)
 record=page.evaluate("api('/api/run?id='+S.run)");assert len(record['points'])==18 and set(record['request']['group_selection'])=={'1','3'};assert all(abs(p['prediction']-80)<1e-4 for p in record['points']);evidence['checks'].append('Staged original import/selection/start produces18 independently known real CNN predictions in selected groups1/3')
 click_control(page,'#experimentToolsOpen');expect(page.locator('#closeExperimentTools')).to_be_visible();page.locator('#closeExperimentTools').click();click_control(page,'#openResults');expect(page.locator('#downloadCsv')).to_be_visible();page.locator('#closeResults').click();page.screenshot(path=str(OUT/'staged-soh.png'),full_page=True)
 assert not evidence['errors'],evidence['errors'];evidence['status']='PASS';(OUT/'result.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('PASS staged first entry, exact original script payloads/order, responsive startup, actual CNN and original tools/results')
