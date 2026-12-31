"""Post-publication Windows check. Uses released EXEs, not rebuilt binaries."""
import json,subprocess,sys,tempfile,time,types,os
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'tools')]
EXPECTED=os.environ.get('EXPECTED_COMMIT') or subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip()
VERSION=(ROOT/'desktop/versions/manager').read_text().strip()
info=types.ModuleType('build_info');info.CHANNEL='huawei';info.VERSION=VERSION;info.COMMIT=EXPECTED
sys.modules['build_info']=info
import releases as R
def checked(exe,args,timeout=240):
    subprocess.run([str(exe),*map(str,args)],check=True,timeout=timeout)
with tempfile.TemporaryDirectory() as work:
    work=Path(work);downloaded={}
    for component in ('manager','flasher','pc','esp32','source'):
        manifest=R.component_release(component)
        assert manifest['component']==component and manifest['version']==VERSION and manifest['commit']==EXPECTED,manifest
        assert not R.update_available(manifest,VERSION)
        for name in manifest['files']:
            path=R.download(manifest,name,work/component);downloaded[name]=path
            assert R.sha(path)==manifest['files'][name]['sha256']
            if name.endswith('.exe'):
                marker=work/(name+'.probe')
                checked(path,['--update-probe',marker])
                assert marker.read_text('ascii')==EXPECTED
        print('PASS: live Huawei index, manifest, download, size/SHA256 and version identity:',component,flush=True)
    for name,arg in [('FluxScope-Huawei-Manager.exe','--smoke-huawei'),('FluxScope-ESP32-Flasher.exe','--smoke-online'),('FluxScope-PC.exe','--smoke-pc')]:
        log=work/(name+'.callbacks')
        checked(downloaded[name],[arg,log],timeout=300)
        assert log.read_text('utf-8').startswith('PASS'),log.read_text('utf-8')
        print('PASS: released EXE callbacks:',name,log.read_text('utf-8'),flush=True)
    # Use the identical released source's actual Manager check/update Tk buttons
    # against the live, now-published component indexes. No SSH or deployment.
    import tkinter as tk
    import huawei_manager as H
    w=tk.Tk();w.withdraw();manager=H.Manager(w);manager.settings=work/'manager-settings'
    failure=[];phase=0;deadline=time.monotonic()+240
    def tick():
        global phase
        try:
            if time.monotonic()>deadline:raise RuntimeError('Live manager update button timeout')
            if manager.busy:w.after(100,tick);return
            if phase==0:
                text=manager.release_text.get()
                assert '检测失败' not in text,text
                for label in ('管理器','烧录器','电脑工作台','设备固件','服务器源码'):assert label+'：V'+VERSION in text,text
                assert manager.manifest['tag']=='huawei-manager-'+VERSION
                phase=1
                with patch.object(H.messagebox,'askyesno',return_value=True):manager.callback_buttons['更新软件'].invoke()
            else:
                assert '已经是最新版本' in manager.log.get('1.0','end')
                w.destroy();return
            w.after(100,tick)
        except Exception as exc:failure.append(str(exc));w.destroy()
    manager.callback_buttons['检测更新'].invoke();w.after(100,tick);w.mainloop()
    assert not failure,failure
    print('PASS: actual Manager live check and no-update callbacks; all five channels verified',flush=True)
print('PASS: post-publication Huawei Windows verification complete')
