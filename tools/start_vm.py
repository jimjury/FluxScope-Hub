"""One launcher, original local FluxScope plus an authenticated read-only Funnel endpoint."""
import argparse, json, os, shutil, subprocess, sys, threading, socket
from pathlib import Path
from share_vm import ROOT,RUNTIME,ReadServer,index,load_token
from import_local_archive import main as import_archive
from access_registry import Registry

def main():
    ap=argparse.ArgumentParser();ap.add_argument('archive',nargs='?');a=ap.parse_args()
    if a.archive:import_archive(a.archive)
    elif (ROOT/'SOC_View.zip').is_file() and not json.loads((RUNTIME/'config/catalog.json').read_text(encoding='utf-8-sig')).get('datasets'):import_archive(ROOT/'SOC_View.zip')
    catalog,blobs=index(RUNTIME)
    if not catalog['datasets'] or not catalog['weights']:
        print('No registered assets. Drag SOC_View.zip onto START_VM.cmd, or place it next to START_VM.cmd.');return 2
    token=load_token()
    try:srv=ReadServer(('127.0.0.1',8766),token,(catalog,blobs),ROOT/'private'/'service-metrics.json',RUNTIME,access=Registry(ROOT/'private'/'access-control.sqlite3'))
    except OSError as e:
        print('HUB_PORT_8766: resource service already running or port occupied:',e);return 2
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    proc=None
    try:
        with socket.socket() as probe:
            local_running=probe.connect_ex(('127.0.0.1',8879))==0
        if local_running:
            print('HUB_PORT_8879: local UI port already in use. Reusing existing availability; no process killed.')
        else:proc=subprocess.Popen([sys.executable,'-B',str(RUNTIME/'main.py'),'serve'],cwd=RUNTIME)
        print('\nResource counts:',{k:len(v) for k,v in catalog.items()})
        print('Local resource health: http://127.0.0.1:8766/health')
        print('Read token: private/read-token.txt (not printed)',flush=True)
        exe=shutil.which('tailscale')
        if not exe and os.name=='nt':
            p=Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Tailscale'/'tailscale.exe'
            if p.is_file():exe=str(p)
        if exe:
            print('\nEnabling Funnel for the authenticated resource endpoint ONLY. Follow first-time browser authorization if prompted.',flush=True)
            # Inspect existing Funnel configuration before changing it.
            result=subprocess.run([exe,'funnel','status','--json'],capture_output=True,text=True,check=False)
            try: existing=json.loads(result.stdout or '{}') if result.returncode==0 else None
            except ValueError:existing=None
            web=(existing or {}).get('Web') or {};proxies=[h.get('Proxy') for w in web.values() for h in (w.get('Handlers') or {}).values()]
            safe=existing is not None and not (existing.get('TCP') or web)
            ours=bool(proxies) and all(x in ('http://127.0.0.1:8766','http://localhost:8766') for x in proxies)
            if safe:
                status=subprocess.run([exe,'funnel','--bg','http://127.0.0.1:8766'],check=False)
                if status.returncode:print('Funnel not enabled. Local service remains available. Complete first-time authorization.',flush=True)
            elif not ours:print('Existing or unverified Funnel configuration: no automatic changes. Review tailscale funnel status; then enable port 8766 manually.',flush=True)
            subprocess.run([exe,'funnel','status'],check=False)
        else:print('Tailscale CLI not found. Install/login on VM, then run tailscale funnel --bg 8766.',flush=True)
        print('\nKeep this window running. Copy the https://...ts.net URL and the private read token into ESP32 Network settings.',flush=True)
        # Keep sharing alive even if the optional local inference UI exits.
        threading.Event().wait()
    except KeyboardInterrupt:pass
    finally:
        srv.shutdown();srv.server_close()
        if proc and proc.poll() is None:proc.terminate()
    return 0
if __name__=='__main__':raise SystemExit(main())
