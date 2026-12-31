"""Cloud-only synthetic ESP32 API; serves the authentic staged workbench unchanged.

Bind loopback on the ephemeral GitHub runner. No real board, credentials or research
assets are used. A successful fixture test is not a physical ESP32 acceptance.
"""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import json
import importlib.util

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "firmware/web_image"
assert (STAGE / "fluxscope/index.html").is_file(), "Run tools/stage_web.py first"
_spec = importlib.util.spec_from_file_location("public_soh_fixture", ROOT / "tests/soh_fixture.py")
_fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixture)
_model, _data, _catalog = _fixture.fixture(groups=3)


class Handler(SimpleHTTPRequestHandler):
    session_valid = True
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STAGE), **kwargs)

    def log_message(self, *_):
        pass  # Never log request bodies or session values.

    def packet(self, value, code=200, cookie=False):
        # Structured fixture diagnostics deliberately omit all credentials/bodies.
        print(json.dumps({"method": self.command, "path": urlsplit(self.path).path, "status": code, "cookie_present": bool(self.headers.get("Cookie"))}), flush=True)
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
        if path == "/__fixture/science":
            return self.packet({"model": _model, "data": _data})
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
            return self.packet({"ok": True})
        return super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= 4096:
            return self.packet({"error": "TOO_LARGE"}, 413)
        raw = self.rfile.read(length)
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
    ThreadingHTTPServer(("127.0.0.1", 18943), Handler).serve_forever()
