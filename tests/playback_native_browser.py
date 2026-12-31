"""Four-choice PC workbench served by the actual isolated local Python service."""
import json,shutil,socket,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='flux-playback-native-') as folder:
 root=Path(folder)
 for name in ('app','web'):shutil.copytree(ROOT/'runtime'/name,root/name,ignore=shutil.ignore_patterns('__pycache__'))
 shutil.copy2(ROOT/'runtime/main.py',root/'main.py')
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 with (root/'server.log').open('w',encoding='utf-8') as log:
  process=subprocess.Popen([sys.executable,'-B',str(root/'main.py'),'serve','--no-browser','--port',str(port)],cwd=root,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  try:
   url=f'http://127.0.0.1:{port}/'
   for _ in range(100):
    try:urllib.request.urlopen(url,timeout=1).close();break
    except OSError:
     if process.poll() is not None:raise RuntimeError((root/'server.log').read_text(encoding='utf-8'))
     time.sleep(.1)
   else:raise AssertionError('PC service did not start')
   with sync_playwright() as pw:
    browser=pw.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(url);page.wait_for_function('window.FluxWorkbenchReady&&!!document.body.dataset.workbenchLayout')
    assert not page.evaluate('S.browserEdition')
    select=page.locator('#mobileSpeed');assert select.locator('option').all_text_contents()==['0.5×','1×','2×','最大'];expect(select).to_have_value('1')
    select.select_option('2');assert page.evaluate('speed()')=='max70'
    page.evaluate('saveWorkspace()');page.reload();page.wait_for_function('window.FluxWorkbenchReady');expect(page.locator('#mobileSpeed')).to_have_value('1')
    page.set_viewport_size({'width':390,'height':844});page.wait_for_function('document.body.classList.contains("mobile-layout")');expect(page.locator('#mobileSpeed')).to_have_value('1')
    assert not errors,errors;browser.close()
   print('PASS actual PC service: four choices, max70 selection, reload defaults to 1x, same phone control; isolated data')
  finally:process.terminate();process.wait(timeout=15)
