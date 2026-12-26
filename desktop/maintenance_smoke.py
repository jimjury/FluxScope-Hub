"""Actual packaged export callback and PE/loaded identity check; no device mutation."""
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
import zipfile
import component_status as D
import releases as R


def schedule(window,button,component,details=None):
    report=Path(sys.argv[sys.argv.index('--maintenance-smoke')+1]).resolve()
    destination=report.with_suffix('.zip');deadline=time.monotonic()+40;started=False
    from tkinter import filedialog
    mocked=patch.object(filedialog,'asksaveasfilename',return_value=str(destination));mocked.start()
    def finish():
        nonlocal started
        try:
            if not started:
                started=True;window.update_idletasks()
                import common as C
                import threading
                from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
                class Health(BaseHTTPRequestHandler):
                    def do_GET(self):
                        raw=b'{"status":"ok"}';self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
                    def log_message(self,*args):pass
                server=ThreadingHTTPServer(('127.0.0.1',0),Health)
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                try:
                    response=C.probe('http://127.0.0.1:'+str(server.server_port)+'/health',timeout=2)
                    assert response.get('status')==200,'packaged HTTP probe: '+json.dumps(response)
                finally:server.shutdown();server.server_close();worker.join(2)
                assert button.winfo_ismapped(),'export control hidden'
                assert button.winfo_width()>=button.winfo_reqwidth(),'export control clipped'
                assert button.winfo_rootx()+button.winfo_width()<=window.winfo_rootx()+window.winfo_width(),'export outside window'
                button.invoke()
            if not destination.is_file():
                if details and '失败' in str(details()):raise AssertionError(str(details())[-2500:])
                if time.monotonic()>deadline:
                    visible=[]
                    def visit(parent):
                        for child in parent.winfo_children():
                            try:
                                if child.winfo_class() in ('TLabel','Label'):visible.append(str(child.cget('text')))
                            except Exception:pass
                            visit(child)
                    visit(window)
                    raise AssertionError('export callback timeout; '+str(details() if details else ' | '.join(visible))[-2500:])
                window.after(100,finish);return
            with zipfile.ZipFile(destination) as archive:
                assert set(archive.namelist())=={'status.json','events.jsonl','README.txt'}
                assert json.loads(archive.read('status.json'))['schema']==1
            assert D.CURRENT and D.CURRENT['component']==component and D.CURRENT['version']==R.VERSION,'startup identity missing'
            if getattr(sys,'frozen',False):
                active=D.running(component)
                assert any(x['version']==R.VERSION and x['revision']==R.COMMIT for x in active),'running identity missing'
                assert D.installed(sys.executable)==(R.VERSION,R.COMMIT),'PE identity mismatch'
            report.write_text('PASS: actual export callback, ZIP allowlist, running identity and PE version',encoding='utf-8')
        except Exception as error:
            report.write_text('FAIL: '+str(error),encoding='utf-8')
        finally:
            if report.is_file():mocked.stop();window.destroy()
    window.after(500,finish)
