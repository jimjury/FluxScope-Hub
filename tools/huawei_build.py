"""Build only the requested Huawei desktop components on the Windows CI runner."""
import argparse,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
NAMES={'manager':'FluxScope-Huawei-Manager','flasher':'FluxScope-ESP32-Flasher','pc':'FluxScope-PC'}
def main():
    p=argparse.ArgumentParser();p.add_argument('components');p.add_argument('commit');a=p.parse_args()
    components=json.loads(a.components)
    if not set(components)<=set(NAMES):raise ValueError('Unknown desktop component')
    for component in components:
        version=(ROOT/'desktop/versions'/component).read_text().strip()
        (ROOT/'desktop/build_info.py').write_text(f'COMMIT = "{a.commit}"\nCHANNEL = "huawei"\nVERSION = "{version}"\n',encoding='ascii')
        name=NAMES[component]
        subprocess.run([sys.executable,'tools/windows_version.py',component],check=True)
        extra=['--paths','tools','--hidden-import','ota_mirror','--hidden-import','ota_package','--collect-all','paramiko','--collect-all','cryptography'] if component=='manager' else []
        if component=='flasher':
            for module in ('esptool','espsecure','espefuse','serial'):extra+=['--collect-all',module]
        source='huawei_manager' if component=='manager' else component
        subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onefile','--windowed','--paths','tools','--paths','runtime','--version-file',f'build/{component}-version.txt','--name',name,*extra,'desktop/'+source+'.py'],check=True)
        exe=ROOT/'dist'/(name+'.exe')
        subprocess.run([str(exe),'--smoke'],check=True,timeout=60)
        marker=ROOT/(name+'.version')
        subprocess.run([str(exe),'--update-probe',str(marker)],check=True,timeout=60)
        if marker.read_text('ascii')!=a.commit:raise ValueError('EXE build identity mismatch')
        if component in ('manager','flasher'):
            subprocess.run([sys.executable,'tests/huawei_startup_ack.py',str(exe),a.commit],check=True,timeout=60)
        if component=='manager':
            log=ROOT/'huawei-manager-callbacks.log'
            subprocess.run([str(exe),'--smoke-huawei',str(log)],check=True,timeout=90)
            if log.read_text('utf-8')!='PASS':raise ValueError('Huawei actual callbacks failed: '+log.read_text('utf-8'))
        if component=='flasher':
            log=ROOT/'huawei-engine.log'
            subprocess.run([str(exe),'--engine',str(log),'version'],check=True,timeout=60)
            if '4.14.0' not in log.read_text():raise ValueError('Bundled engine mismatch')
        if component=='pc':
            log=ROOT/'huawei-pc.log'
            subprocess.run([str(exe),'--smoke-pc',str(log)],check=True,timeout=60)
            if log.read_text()!='PASS':raise ValueError('PC actual callback regression failed')
if __name__=='__main__':main()
