"""Actual plot callbacks on both shipped local and ESP32 browser observatories."""
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from functools import partial
import json
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
class Handler(SimpleHTTPRequestHandler):
 def do_GET(self):
  if self.path.startswith('/api/bootstrap'):
   raw=json.dumps({'token':'test','catalog':{'models':[],'weights':[],'datasets':[]},'version':'test','root':'local','envs':[],'settings':{}}).encode()
   self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(raw)
  elif self.path.startswith('/api/'):
   self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{}')
  else:super().do_GET()
 def log_message(self,*a):pass
with sync_playwright() as pw:
 browser=pw.chromium.launch(headless=True)
 for edition in ('web','site'):
  server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime'/edition)))
  Thread(target=server.serve_forever,daemon=True).start()
  page=browser.new_page(viewport={'width':1440,'height':900})
  try:
   page.goto(f'http://127.0.0.1:{server.server_port}/')
   page.wait_for_function("typeof S!=='undefined' && !!S.overviewZoom && !!document.getElementById('warmupCurve').onclick")
   assert page.locator(".eyebrow,.overline,.kicker").count()==0
   for status in ("ready","running","paused","completed","failed","interrupted"):
    page.evaluate("(status)=>setStatus(status)",status)
    assert page.locator("#transportTitle").inner_text().strip()
    assert page.locator("#runBadge small").count()==0
   page.evaluate("setStatus('ready')")
   assert not page.locator("body").inner_text().find("READY TO OBSERVE")>=0
   page.evaluate("""() => {
     S.runOutputs=[{id:'prediction',label:'SOC',unit:'%',factor:1}];
     S.runTargets={prediction:{column:'SOC',factor:1}};S.requestWarmup=2;
     S.points=Array.from({length:4},(_,row)=>({row,time:row,prediction:100-row,truth:99-row,features:[1,2,3]}));
     S.overviewZoom.range=null;
     window.seriesCapture=[];const original=drawCanvas;
     drawCanvas=function(canvas,points,series,...args){
       if(canvas?.id==='mainChart')window.seriesCapture=series.map(s=>({dash:!!s.dash,values:points.map(s.value)}));
       return original(canvas,points,series,...args);
     };
     draw();
   }""")
   page.wait_for_function("window.seriesCapture.length===2 && seriesCapture[0].values.length===4")
   expected=page.evaluate("seriesCapture");assert expected[0]['values']==[100,99,98,97],expected
   page.locator('#warmupCurve').click();page.wait_for_function("seriesCapture[0].values[0]===null && seriesCapture[0].values[2]===98")
   assert page.evaluate("seriesCapture[1].values")==[99,98,97,96]
   page.locator('#mainPredLegend').click();page.wait_for_function("seriesCapture.length===1 && seriesCapture[0].dash")
   page.locator('#mainTruthLegend').click();page.wait_for_function("seriesCapture.length===0")
   page.locator('#mainPredLegend').click();page.locator('#warmupCurve').click();page.locator('#mainTruthLegend').click()
   page.wait_for_function("seriesCapture.length===2 && seriesCapture[0].values[0]===100")
   assert page.evaluate("seriesCapture")==expected
   assert page.evaluate("S.points.map(p=>p.prediction)")==[100,99,98,97]
   for width in (1440,1000,650,390):
    page.set_viewport_size({'width':width,'height':900})
    page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
   print('PASS:',edition,'three curve controls, warmup, original data preserved, responsive layout')
  finally:page.close();server.shutdown();server.server_close()
 browser.close()
