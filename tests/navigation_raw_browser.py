"""Run the existing complete raw import/search/view regression in every engine."""
import importlib.util,os,json
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];ENGINE=os.environ.get('FLUX_BROWSER','chromium')
OUT=ROOT/'reports/v1212'/ENGINE;OUT.mkdir(parents=True,exist_ok=True)
spec=importlib.util.spec_from_file_location('browser_smoke',ROOT/'runtime/tests/browser_smoke.py');smoke=importlib.util.module_from_spec(spec);spec.loader.exec_module(smoke)
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT/'runtime/site')));Thread(target=server.serve_forever,daemon=True).start()
try:
 with sync_playwright() as pw:
  browser=getattr(pw,ENGINE).launch();errors=[]
  try:
   smoke.file_pickers_and_raw_view(browser,server.server_port,errors)
   assert not errors,errors
   print('PASS existing raw file picker, 8-column pagination/search/detail, mobile and normalized views, model import and clear-search restores 6 charts in '+ENGINE)
  except BaseException:
   for context in browser.contexts:
    for page in context.pages:
     try:
      print('RAW_DIAGNOSTIC',json.dumps(page.evaluate('()=>({url:location.href,history:history.state,tab:S.tab,view:S.view,query:document.getElementById("rawSearch").value,columns:S.raw?.data?.columns,hidden:[...(S.raw?.hidden||[])],visible:S.raw?.visible?.map(c=>c.name),page:S.raw?.page})'),ensure_ascii=False),flush=True)
      page.screenshot(path=str(OUT/'raw-failure.png'),full_page=True)
     except Exception:pass
   raise
  finally:browser.close()
finally:server.shutdown();server.server_close()
