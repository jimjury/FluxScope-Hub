"""A loopback device fixture and real browser networking; no request interception.

The synthetic SOH worker supplies a saved result whose identity/data must survive
offline retry, HTTP failure, invalid device JSON and eventual explicit recovery.
This fixture is not hardware evidence; the separate live audit covers ESP32.
"""
import json, os, sys
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from soh_workspace_browser import Handler as BaseHandler

state = {'mode': 'valid', 'probes': 0}

class Handler(BaseHandler):
    def do_GET(self):
        if urlsplit(self.path).path == '/api/device/status':
            state['probes'] += 1
            if state['mode'] == 'failed':
                return self.send(503, {'error': 'test device unavailable'})
            if state['mode'] == 'invalid':
                return self.send(200, {'ok': True})
            return self.send(200, {'device_id': 'fixture-device', 'version': '1.2.20'})
        super().do_GET()

def main():
    # 127.0.0.2 is loopback, while exercising the gateway branch rather than the
    # product's explicit localhost/127.0.0.1 standalone-host exception.
    server = ThreadingHTTPServer(('127.0.0.2', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    engine = os.environ.get('FLUX_TEST_ENGINE', 'chromium')
    out = ROOT / 'reports' / 'device-reconnect' / engine
    out.mkdir(parents=True, exist_ok=True)
    report = {'status': 'RUNNING', 'checks': []}
    try:
        with sync_playwright() as pw:
            browser = getattr(pw, engine).launch()
            context = browser.new_context(viewport={'width': 375, 'height': 812})
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(f'http://127.0.0.2:{server.server_port}/fluxscope/?profile=soh')
            page.wait_for_function('window.sohProfile?.state.task && window.FluxDeviceConnection && window.FluxExperimentTools')
            page.click('#startBtn')
            page.wait_for_function('sohProfile.state.job&&!sohProfile.state.active')
            before = page.evaluate('({run:S.run,points:S.points,received:sohProfile.state.received})')
            assert len(before['received']) == 9
            context.set_offline(True)
            page.evaluate('async()=>{try{await fetch(new URL("/api/device/status",location.href).href)}catch{}}')
            notice = page.locator('.connection-feedback')
            expect(notice).to_be_visible()
            retry = notice.get_by_role('button', name='重新连接', exact=True)
            for _ in range(2):
                retry.click()
                expect(retry).to_be_enabled()
                expect(notice).to_be_visible()
                assert page.evaluate('S.run') == before['run']
            report['checks'].append('offline retries never claim successful device reconnection')
            context.set_offline(False)
            for mode in ('failed', 'invalid'):
                state['mode'] = mode
                retry.click()
                expect(retry).to_be_enabled()
                expect(notice).to_be_visible()
            report['checks'].append('HTTP 503 and invalid HTTP 200 device responses retain the error and results')
            state['mode'] = 'valid'
            retry.click()
            expect(notice).not_to_be_visible()
            after = page.evaluate('({run:S.run,points:S.points,received:sohProfile.state.received})')
            assert after == before
            assert not page.evaluate('S.active||sohProfile.state.active')
            report['checks'].append('explicit valid device recovery preserves the original run and complete points without recomputation')
            assert not errors, errors
            page.screenshot(path=str(out / 'recovered.png'))
            report.update(status='PASS', page_errors=errors)
            browser.close()
    finally:
        server.shutdown()
        (out / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('PASS:', engine, len(report['checks']), 'device reconnect behavior chains; loopback fixture')

if __name__ == '__main__':
    main()
