"""Cloud-only synthetic ESP32 API; serves the authentic staged workbench unchanged.

Bind loopback on the ephemeral GitHub runner. No real board, credentials or research
assets are used. A successful fixture test is not a physical ESP32 acceptance.
"""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import json
import importlib.util
import threading
import hashlib

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "firmware/web_image"
assert (STAGE / "fluxscope/index.html").is_file(), "Run tools/stage_web.py first"
_spec = importlib.util.spec_from_file_location("public_soh_fixture", ROOT / "tests/soh_fixture.py")
_fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixture)
_model, _data, _catalog = _fixture.fixture(groups=3)
_outside_requests = []
_export_text = 'sample,prediction,label\n' + ''.join(f'{i},80.0,公开合成\n' for i in range(5000))
_export_bytes = _export_text.encode('utf-8')

class OutsideHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def do_GET(self):
        _outside_requests.append(self.command)
        self.send_response(200); self.end_headers(); self.wfile.write(b"outside")
    do_POST = do_GET


class Handler(SimpleHTTPRequestHandler):
    session_valid = True
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STAGE), **kwargs)

    def log_message(self, *_):
        pass  # Never log request bodies or session values.

    def send_response(self, code, message=None):
        print(json.dumps({"method": self.command, "path": urlsplit(self.path).path, "status": code, "cookie_present": bool(self.headers.get("Cookie"))}), flush=True)
        return super().send_response(code, message)

    def packet(self, value, code=200, cookie=False):
        # Structured fixture diagnostics deliberately omit all credentials/bodies.
        raw = json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        if cookie:
            self.send_header("Set-Cookie", "hub_session=synthetic-cloud-fixture; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/__fixture/protocol-range":
            ranges={"bytes=0-7":(0,7),"bytes=8-15":(8,15),"bytes=8-11":(8,11),"bytes=-8":(8,15)}
            selected=ranges.get(self.headers.get("Range"))
            if self.headers.get("X-Flux-Server") != "https://selected.example" or selected is None:
                return self.packet({"error": "MISSING_ORIGINAL_HEADERS"}, 400)
            start,end=selected;body=b"abcdefghijklmnop"[start:end+1]
            self.send_response(206)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Range", f"bytes {start}-{end}/16")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Fixture-Server", self.headers["X-Flux-Server"])
            self.end_headers(); self.wfile.write(body); return
        if path == "/__fixture/protocol-error":
            return self.packet({"error": "SYNTHETIC_BUSY"}, 429)
        if path == "/__fixture/boundary/count":
            return self.packet({"requests": len(_outside_requests)})
        if path == "/__fixture/boundary/redirect":
            self.send_response(302)
            self.send_header("Location", "http://10.0.2.2:18944/forbidden")
            self.end_headers(); return
        if path in ("/__fixture/boundary", "/__fixture/boundary/worker.js"):
            worker = path.endswith("worker.js")
            raw = ('''self.onmessage=async()=>{for(const url of ['http://10.0.2.2:18944/forbidden','/__fixture/boundary/redirect']){try{await fetch(url)}catch(e){}}try{importScripts('/__fixture/boundary/redirect')}catch(e){}postMessage('worker-complete')};''' if worker else '''<!doctype html><meta charset="utf-8"><title>Selected-device boundary fixture</title><script>
            window.boundary={violations:0,done:false,worker:false,blob:false,protocol:false};document.addEventListener('securitypolicyviolation',()=>boundary.violations++);
            async function test(){
              try{boundary.protocolDetail=[];for(const [request,body,range] of [['0-7','abcdefgh','0-7'],['8-15','ijklmnop','8-15'],['8-11','ijkl','8-11'],['-8','ijklmnop','8-15']]){const part=await fetch('/__fixture/protocol-range',{headers:{'X-Flux-Server':'https://selected.example','Range':'bytes='+request}});const bytes=await part.text();const item={request,status:part.status,bytes,range:part.headers.get('Content-Range'),length:part.headers.get('Content-Length'),server:part.headers.get('X-Fixture-Server')};item.ok=item.status===206&&bytes===body&&item.range==='bytes '+range+'/16'&&item.length===String(body.length)&&item.server==='https://selected.example';boundary.protocolDetail.push(item)}const busy=await fetch('/__fixture/protocol-error');const error=await busy.json();boundary.protocolErrorDetail={status:busy.status,error:error.error};boundary.protocol=boundary.protocolDetail.every(x=>x.ok)&&busy.status===429&&error.error==='SYNTHETIC_BUSY'}catch(e){boundary.protocolError=String(e)}
              const blobURL=URL.createObjectURL(new Blob(['synthetic-blob-integrity'],{type:'text/plain'}));try{boundary.blob=await(await fetch(blobURL)).text()==='synthetic-blob-integrity'}finally{URL.revokeObjectURL(blobURL)}
              for(const url of ['http://10.0.2.2:18944/forbidden','/__fixture/boundary/redirect']){
                try{await fetch(url)}catch(e){}
                for(const tag of ['img','script','iframe']){const e=document.createElement(tag);e.src=url;document.body.appendChild(e)}
              }
              try{const w=new Worker('/__fixture/boundary/worker.js');w.onmessage=()=>{boundary.worker=true;w.terminate()};w.postMessage('start')}catch(e){}
              boundary.done=true;
            }window.addEventListener('load',test);
            </script><body>Only synthetic network probes</body>''').encode()
            self.send_response(200);self.send_header("Content-Type", "application/javascript" if worker else "text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if path == "/__fixture/science":
            return self.packet({"model": _model, "data": _data})
        if path == "/__fixture/export/meta":
            return self.packet({"name":"构造结果-α.csv","bytes":len(_export_bytes),"sha256":hashlib.sha256(_export_bytes).hexdigest()})
        if path == "/__fixture/export":
            raw = '''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>System file fixture</title><style>body{font:16px sans-serif;padding:16px}button{display:block;min-height:48px;margin:12px 0;padding:10px 16px}</style><p>Synthetic system-file test fixture</p><button id="export">Export synthetic CSV</button><button id="export-detached">Export detached CSV</button><button id="import-trigger" onclick="document.getElementById('import').click()">Import saved synthetic CSV</button><input id="import" hidden type="file" accept=".csv,text/csv"><script>
              localStorage.setItem('native-export-record','preserved');
              const exportCSV=detached=>{const text='sample,prediction,label\\n'+Array.from({length:5000},(_,i)=>i+',80.0,公开合成\\n').join('');const blob=new Blob([text],{type:'text/csv;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='构造结果-α.csv';if(!detached)document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000)};
              document.getElementById('export').onclick=()=>exportCSV(false);document.getElementById('export-detached').onclick=()=>exportCSV(true);
              document.getElementById('import').onchange=async e=>{try{const f=e.target.files[0],actual=new Uint8Array(await f.arrayBuffer());const expected=new TextEncoder().encode('sample,prediction,label\\n'+Array.from({length:5000},(_,i)=>i+',80.0,公开合成\\n').join(''));window.nativeImported={name:f.name,bytes:actual.length,same:actual.length===expected.length&&actual.every((v,i)=>v===expected[i])}}catch(e){window.nativeImported={error:String(e)}}};
              </script>'''.encode()
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw);return
        authenticated = self.session_valid and "hub_session=synthetic-cloud-fixture" in self.headers.get("Cookie", "")
        if path == "/api/mobile/state":
            return self.packet(dict(hostname="fluxscope-f00d01", password_set=True, via_ap=True, authenticated=authenticated))
        if path == "/api/device/status":
            if not authenticated:
                return self.packet({"error": "AUTH_REQUIRED"}, 403)
            return self.packet(dict(device_id="010203F00D01", name="模拟 ESP32 · 云端验收夹具", version="1.2.43", wifi=True, brightness=25))
        if path == "/api/sd/status":
            return self.packet(dict(mounted=False, ejected=False, busy=False))
        if path.startswith("/api/"):
            return self.packet({"error": "FIXTURE_ENDPOINT_NOT_IMPLEMENTED"}, 404)
        return super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= 4096:
            return self.packet({"error": "TOO_LARGE"}, 413)
        raw = self.rfile.read(length)
        if urlsplit(self.path).path == "/api/session/heartbeat":
            # main.c heartbeat_handler uses allowed(): USB or an authenticated mobile session.
            authenticated = self.session_valid and "hub_session=synthetic-cloud-fixture" in self.headers.get("Cookie", "")
            if not authenticated:
                return self.packet({"error":"DEVICE_AUTH_REQUIRED: open /mobile.html"},403)
            try:
                assert isinstance(json.loads(raw),dict)
            except (ValueError,AssertionError):
                return self.packet({"error":"Invalid JSON"},400)
            return self.packet({"ok":True})
        if urlsplit(self.path).path == "/__fixture/session/expire":
            if self.headers.get("X-FluxScope-Fixture-Control") != "synthetic-test":
                return self.packet({"error": "FIXTURE_CONTROL_REQUIRED"}, 403)
            Handler.session_valid = False
            return self.packet({"ok": True})
        if urlsplit(self.path).path == "/api/mobile/login":
            try:
                valid = json.loads(raw).get("password") == "synthetic-only-password"
            except (ValueError, AttributeError):
                valid = False
            if valid:
                Handler.session_valid = True
            return self.packet({"ok": valid}, 200 if valid else 403, cookie=valid)
        return self.packet({"error": "FIXTURE_ENDPOINT_NOT_IMPLEMENTED"}, 404)


if __name__ == "__main__":
    outside = ThreadingHTTPServer(("127.0.0.1", 18944), OutsideHandler)
    threading.Thread(target=outside.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", 18943), Handler).serve_forever()
