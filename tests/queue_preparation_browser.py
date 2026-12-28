"""Removed imported resource: deterministic failure, stop/continue policy, real surviving GRU runs."""
from pathlib import Path
from ui_navigation_support import click_control,reveal_control,set_playback_speed
from threading import Thread
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import json,os
ROOT=Path(__file__).resolve().parents[1];model=json.loads((ROOT/'runtime/site/demo/model.flux.json').read_text(encoding='utf-8-sig'))
raw=(','.join(model['features'])+'\n'+'\n'.join('.1,.2' for _ in range(40))+'\n').encode()
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
 def translate_path(self,path):return str(ROOT/'runtime/site'/urlsplit(path).path.removeprefix('/fluxscope/'))
def main():
 server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as pw:
   b=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();p=b.new_page(viewport={'width':1440,'height':900});errors=[];p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:d.accept())
   def tool(tab):
    if not p.locator('#experimentTools').is_visible():click_control(p,'#experimentToolsOpen')
    p.click('[data-tool-tab="'+tab+'"]')
   p.goto(f'http://127.0.0.1:{server.server_port}/fluxscope/');click_control(p,'#chooseLocalData');p.click('#importProcessed');p.locator('#importDataFile').set_input_files({'name':'queue-fixture.csv','mimeType':'text/csv','buffer':raw});p.click('#importDataBtn');p.wait_for_function('S.catalog.datasets.length===1');weights={};plans={}
   for label in ('A','B'):
    if p.locator('#experimentTools').is_visible():p.keyboard.press('Escape')
    click_control(p,'[data-tab=assets]');p.locator('#importWeightFile').set_input_files({'name':'queue-'+label+'.flux.json','mimeType':'application/json','buffer':json.dumps({**model,'name':'Queue '+label}).encode()});n=len(weights)+1;p.click('#importModelBtn');p.wait_for_function('(n)=>S.catalog.weights.length===n',arg=n);weights[label]=p.evaluate('S.catalog.weights.at(-1).id');click_control(p,'[data-tab=studio]');reveal_control(p,'#trustedModel').check();set_playback_speed(p,'6');tool('plans');p.select_option('#savedPlan','');p.locator('#planName').fill('Plan '+label)
    for item in p.locator('#planModels input').all():item.uncheck()
    p.locator('#planModels input[value="'+weights[label]+'"]').check();p.click('#savePlan');p.wait_for_function('(name)=>FluxExperimentTools.state.plans.some(p=>p.name===name)&&!FluxExperimentTools.state.planBusy',arg='Plan '+label);plans[label]=p.locator('#savedPlan').input_value();assert plans[label];p.click('#enqueuePlan')
   p.keyboard.press('Escape');click_control(p,'[data-tab=studio]');mid=p.evaluate('(id)=>S.catalog.weights.find(w=>w.id===id).model_id',weights['A']);reveal_control(p,'#modelSelect').select_option(mid);reveal_control(p,'#weightSelect').select_option(weights['A']);click_control(p,'[data-tab=assets]');p.click('#archiveImportedWeight');p.wait_for_function('(id)=>!S.catalog.weights.some(w=>w.id===id)',arg=weights['A'])
   tool('queue');p.select_option('#queuePolicy','stop');p.click('#queueStart');p.wait_for_function('!FluxExperimentTools.state.queue');jobs=p.evaluate('FluxExperimentTools.state.jobs');assert [j['status'] for j in jobs]==['failed','waiting'] and not jobs[0].get('run');assert '模型' in jobs[0]['error'] and '连接中断' not in jobs[0]['error']
   p.click('#queueStart');p.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs[1].status==="completed"',timeout=20000);first=p.evaluate('FluxExperimentTools.state.jobs[1].run');record=p.evaluate('(id)=>api("/api/events?id="+id)',first);assert record['status']=='completed' and len(record['points'])==40
   p.locator('[data-retry="0"]').click();tool('plans');p.select_option('#savedPlan',plans['B']);p.click('#enqueuePlan');tool('queue');p.select_option('#queuePolicy','continue');p.click('#queueStart');p.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs[2].status==="completed"',timeout=20000);jobs=p.evaluate('FluxExperimentTools.state.jobs');assert [j['status'] for j in jobs]==['failed','completed','completed'];assert not jobs[0].get('run') and first!=jobs[2]['run'];assert len(p.evaluate('api("/api/history")'))==2;assert not errors,errors;b.close()
 finally:server.shutdown();server.server_close()
 print('PASS: removed resource fails without a job or connection error; stop keeps next waiting; continue executes surviving model once; explicit retry never executes removed resource')
if __name__=='__main__':main()
