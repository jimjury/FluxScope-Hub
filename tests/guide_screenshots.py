"""Capture real browser screens and exercise the published manual example in both modes."""
import json,sys,subprocess,tempfile,shutil,socket,time,urllib.request
from pathlib import Path
from functools import partial
from threading import Thread
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright,expect
from ui_navigation_support import reveal_control,click_control
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'guide-output'/'screenshots';OUT.mkdir(parents=True,exist_ok=True)
EX=ROOT/'docs/examples'
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
def capture(browser,url,edition):
    page=browser.new_page(viewport={'width':1440,'height':1000},reduced_motion='reduce',device_scale_factor=1)
    page.set_default_timeout(45000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def shot(name):page.screenshot(path=str(OUT/(edition+'-'+name+'.png')),full_page=False,animations='disabled')
    try:
        page.goto(url);reveal_control(page,'#chooseLocalData');expect(page.locator('#chooseLocalData')).to_be_visible()
        shot('01-entry')
        page.locator('#chooseLocalData').click();page.locator('#importProcessed').click()
        page.locator('#importDataFile').set_input_files(str(EX/'test_processed.csv'))
        page.locator('#importDataBtn').click()
        expect(page.locator('#importDataResult')).to_contain_text('已登记 64 行')
        page.locator('#importDataCard').scroll_into_view_if_needed();shot('02-data')
        page.locator('#importWeightFile').set_input_files(str(EX/'model.flux.json'))
        page.locator('#importModelBtn').click();expect(page.locator('#importModelResult')).to_contain_text('已登记')
        page.locator('#importModelCard').scroll_into_view_if_needed();shot('03-model')
        click_control(page,'[data-tab=studio]')
        page.locator('#openAdvanced').click()
        page.locator('#timeColumn').select_option('time')
        page.locator('#targetMappings .truth-column').select_option('trend')
        page.locator('#targetMappings .truth-factor').fill('1')
        page.locator('#warmup').fill('0');shot('04-mapping')
        page.locator('#closeAdvanced').click()
        reveal_control(page,'#trustedModel');page.locator('#trustedModel').check()
        page.locator('#mobileSpeed').select_option('3')
        page.locator('#startBtn').click()
        expect(page.locator('#transportTitle')).to_have_text('推理完成',timeout=120000)
        page.wait_for_function('S.points.length===64 && !S.active')
        expect(page.locator('#mainTruthLegend')).to_be_visible();shot('05-result')
        assert page.evaluate("S.points.every(p=>Number.isFinite(p.prediction??p.outputs?.trend?.prediction))")
        assert not errors,errors
        return {'edition':edition,'points':64,'status':'PASS','summary':page.evaluate('S.summary')}
    finally:page.close()
def main():
    static=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(ROOT/'runtime/site')))
    Thread(target=static.serve_forever,daemon=True).start()
    with tempfile.TemporaryDirectory() as d:
        local=Path(d)/'runtime';shutil.copytree(ROOT/'runtime',local,ignore=shutil.ignore_patterns('library','runs','Archive','__pycache__','reports'))
        (local/'config').mkdir(exist_ok=True);(local/'config/catalog.json').write_text(json.dumps({'models':[],'weights':[],'datasets':[]}))
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        with (Path(d)/'server.log').open('w') as log:
            proc=subprocess.Popen([sys.executable,str(local/'main.py'),'serve','--port',str(port),'--no-browser'],cwd=local,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    if proc.poll() is not None:raise RuntimeError('Local server exited')
                    try:
                        urllib.request.urlopen(f'http://127.0.0.1:{port}/',timeout=1).close();break
                    except OSError:time.sleep(.2)
                else:raise RuntimeError('Local server startup timeout')
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True)
                    result=[capture(browser,f'http://127.0.0.1:{static.server_port}/','browser'),capture(browser,f'http://127.0.0.1:{port}/','professional')]
                    browser.close()
                (OUT.parent/'VALIDATION.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            finally:
                proc.terminate();proc.wait(timeout=15);static.shutdown();static.server_close()
if __name__=='__main__':main()
