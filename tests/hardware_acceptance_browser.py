"""Exercise the SAME hardware case code against real bundled UI on loopback, never a board."""
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.parse import urlsplit
import json
import os
import sys
import tempfile
import argparse
import copy
import re
import time
import hashlib
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from hardware_acceptance.core import Context, Evidence, digest, clean_error
from hardware_acceptance import cases
from hardware_acceptance.fixtures import model_and_csv

MODEL, DATA = model_and_csv()
FILES = {'data': DATA, 'model': MODEL}
CATALOG = {'format': 'fluxscope.sd.v1', 'generation': 7, 'resources': [
    {'id': key, 'kind': kind, 'name': name, 'path': path, 'bytes': len(FILES[key]),
     'sha256': digest(FILES[key]), **({'input_kind': 'normalized'} if key == 'data' else {})}
    for key, kind, name, path in [('data', 'dataset', 'Acceptance.csv', 'datasets/data.csv'),
                                ('model', 'model', 'Acceptance.flux.json', 'models/model.flux.json')]]}
STATE = {'mounted': False, 'ejected': False, 'writes': [], 'active': 0,
         'nodes': [{'id': 0, 'url': 'https://fixture.invalid', 'name': 'Fixture',
                    'active': True, 'has_token': False}], 'restart_time': None,
         'ota_checked': False, 'ota_started': False, 'ota_starts': 0}


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def send_json(self, body):
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/api/device/status':
            node = next(x for x in STATE['nodes'] if x['id'] == STATE['active'])
            return self.send_json({'device_id': 'loopback-fixture', 'version': '1.2.23' if STATE['ota_started'] else '1.2.22', 'build_sha': ('b' if STATE['ota_started'] else 'a')*40,
                'cloud_url': node['url'], 'cloud': node['has_token'], 'server_count': len(STATE['nodes']), 'busy': False})
        if path == '/api/device/servers':
            return self.send_json({'items': STATE['nodes'], 'active': STATE['active'], 'count': len(STATE['nodes']), 'max': 8})
        if path == '/api/device/diagnostics':
            return self.send_json({'uptime_s': 1000 if STATE['restart_time'] is None else time.monotonic()-STATE['restart_time']})
        if path == '/api/device/ota/status':
            return self.send_json({'state': 'confirmed' if STATE['ota_started'] else 'available' if STATE['ota_checked'] else 'idle',
                'current_version': '1.2.23' if STATE['ota_started'] else '1.2.22', 'latest_version': '1.2.23', 'commit': 'b'*40,
                'profile': 'rndis', 'busy': False, 'pending_verify': False, 'ota_supported': True, 'ota_trust_ready': True,
                'size': 100, 'web_size': 100})
        if path == '/api/device/ota/check':
            STATE['ota_checked'] = True
            return self.send_json({})
        if path == '/api/sd/status':
            return self.send_json({'mounted': STATE['mounted'], 'ejected': STATE['ejected'], 'busy': False})
        if path == '/api/sd/catalog':
            if not STATE['mounted']:
                self.send_error(409)
                return
            return self.send_json(CATALOG)
        if path == '/api/sd/blob':
            q = parse_qs(urlsplit(self.path).query)
            raw = FILES[q['id'][0]]
            a, b = map(int, re.fullmatch(r'bytes=(\d+)-(\d+)', self.headers['Range']).groups())
            body = raw[a:b+1]
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {a}-{b}/{len(raw)}')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith('/api/'):
            return self.send_json({})
        return super().do_GET()
    def do_POST(self):
        size = int(self.headers.get('Content-Length', '0'))
        raw = self.rfile.read(size)
        path = urlsplit(self.path).path
        if path == '/api/sd/eject':
            STATE.update(mounted=False, ejected=True)
        elif path == '/api/sd/remount':
            STATE.update(mounted=True, ejected=False)
        elif path == '/api/sd/results':
            sha = hashlib.sha256(raw).hexdigest()
            if not STATE['mounted'] or self.headers.get('X-Content-SHA256') != sha:
                self.send_error(409)
                return
            STATE['writes'].append(raw)
            return self.send_json({'ok': True, 'sha256': sha, 'bytes': len(raw),
                'path': f'/fluxscope/results/run-{len(STATE["writes"])}-abcdef12.zip'})
        elif path == '/api/device/servers':
            body = json.loads(raw)
            if body['action'] == 'save':
                assert body.get('id') is None
                STATE['nodes'].append({'id': 1, 'url': body['url'], 'name': body['name'],
                                       'active': True, 'has_token': bool(body['token'])})
                STATE['nodes'][0]['active'] = False
                STATE['active'] = 1
            elif body['action'] == 'select':
                STATE['active'] = body['id']
                for n in STATE['nodes']:
                    n['active'] = n['id'] == STATE['active']
            elif body['action'] == 'delete':
                assert body['id'] == 1 and STATE['active'] == 0
                STATE['nodes'] = [n for n in STATE['nodes'] if n['id'] != 1]
            else:
                self.send_error(403)
                return
        elif path == '/api/cloud/connect':
            body = json.loads(raw)
            node = next(n for n in STATE['nodes'] if n['id'] == STATE['active'])
            assert body['url'] == node['url'] and body['token'] == ''
            # Same-address blank is a patch preserving the existing authorization.
        elif path == '/api/device/restart':
            assert json.loads(raw) == {'confirm': 'restart'}
            STATE['restart_time'] = time.monotonic()
        elif path == '/api/device/ota/start':
            assert json.loads(raw) == {'version': '1.2.23', 'commit': 'b'*40}
            STATE['ota_starts'] += 1
            assert STATE['ota_starts'] == 1
            STATE['ota_started'] = True
        elif path == '/api/hub/jobs':
            body = json.loads(raw)
            assert body.get('compute_token') == 'synthetic-loopback-only'
            action = body['action']
            if action == 'catalog':
                groups = {'models': [{'id': 'm', 'original_id': 'm', 'signature': 'fixture', 'name': 'Fixture',
                                       'features': ['x'], 'adapter': 'builtin'}],
                          'weights': [{'id': 'w', 'model_id': 'm', 'model_signature': 'fixture', 'name': 'Fixture weight'}],
                          'datasets': [{'id': 'd', 'name': 'Fixture data', 'kind': 'normalized', 'columns': ['x'], 'rows': 2}]}
                return self.send_json({'items': groups[body['group']]})
            assert body['job'] == 'c'*32
            if action == 'status':
                return self.send_json({'status': 'completed', 'processed': 2, 'total': 2})
            assert action == 'result', 'Fixture refuses all cloud mutations'
            return self.send_json({'status': 'completed', 'full_rows': 2, 'chart_stride': 1, 'points': [],
                                   'features': [], 'outputs': [], 'metrics': {'RMSE': 0}, 'full_available': False})
        elif path != '/api/session/heartbeat':
            self.send_error(403)
            return
        return self.send_json({})
    def translate_path(self, path):
        path = urlsplit(path).path
        if path == '/health.html':
            return str(ROOT/'firmware/main/health.html')
        base = ROOT/'runtime/site' if path.startswith('/fluxscope/') else ROOT/'web/portal'
        rel = path.removeprefix('/fluxscope/').lstrip('/') or 'index.html'
        target = (base/rel).resolve()
        return str(target if target.is_relative_to(base.resolve()) else base/'missing')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', action='append', dest='cases')
    parser.add_argument('--browser', choices=['chromium', 'firefox', 'webkit'])
    options = parser.parse_args()
    selection = options.cases
    server = ThreadingHTTPServer(('127.0.0.2', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            engine = options.browser or os.environ.get('FLUX_TEST_ENGINE', 'chromium')
            args = SimpleNamespace(device_url=f'http://127.0.0.2:{server.server_port}', allow=[], browser=engine,
                screenshots=False, expected_version='1.2.22', expected_commit='a'*40, expected_device_id='loopback-fixture',
                state_dir=Path(tmp)/'state', ota_timeout=30)
            specs = [('F01', cases.startup, []), ('F03', cases.queue, []),
                     ('F04-init', cases.initialization, []), ('ASSETS', cases.assets, []),
                     ('F05', cases.sd_state, ['sd-state']),
                     ('SD-import', cases.sd_import, ['sd-state']),
                     ('SD-write', cases.sd_write, ['sd-state', 'sd-write']),
                     ('F06', cases.configuration, ['server-config']),
                     ('RESTART', cases.restart, ['restart']),
                     ('F04-query', cases.cloud_query, []), ('OTA', cases.ota, ['ota'])]
            assert not selection or set(selection) <= {s[0] for s in specs}
            output = ROOT/'reports'/'hardware-acceptance'/('fixture-'+engine+'-'+str(time.time_ns()))
            evidence = Evidence(output, 'fixture', [s[0] for s in specs])
            evidence.data['environment'] = 'loopback_real_browser_fixture_not_hardware'
            ctx = Context(args, {'assets': {'fluxscope/device-ui.js': digest((ROOT/'runtime/site/device-ui.js').read_bytes())},
                                'sd': {'data_id': 'data', 'model_id': 'model', 'truth_column': 'truth_pressure'},
                                'cloud': {'soc_job': 'c'*32, 'soc_rows': 2},
                                'ota': {'version': '1.2.23', 'commit': 'b'*40}}, evidence,
                          secret='synthetic-loopback-only')
            for name, fn, grants in specs:
                if selection and name not in selection:
                    continue
                args.allow = grants
                ctx.permissions = set(grants)
                ctx.details = {}
                print('START ' + engine + ' ' + name, flush=True)
                row = {'id': name, 'status': 'RUNNING'}
                evidence.data['cases'].append(row)
                evidence.save()
                try:
                    result = fn(ctx)
                    row.update(status='PASS', result=result)
                except Exception as error:
                    row.update(status='FAIL', reason=clean_error(error))
                    # This job validates the TOOL. Preserve the strict product failure,
                    # and recognize only the independently reproduced #30 fingerprint.
                    probes = [json.loads(f.read_text(encoding='utf-8')) for f in evidence.path.glob('F01-*-network.json')] if name == 'F01' else []
                    probe = next((x for x in probes if x.get('page_state', {}).get('appState') == 'undefined'), {})
                    events = probe.get('events', [])
                    state = probe.get('page_state', {})
                    early = any(e.get('path') == '/fluxscope/app.js' and e.get('state') == 'loading'
                                and e.get('loading_present') is False for e in state.get('script_errors', []))
                    known = engine == 'firefox' and name == 'F01' and early and state.get('appState') == 'undefined' \
                        and any(e.get('path') == '/fluxscope/app.js' and e.get('status') == 503 for e in events) \
                        and not any(e.get('kind') == 'pageerror' for e in events) and not probe.get('violations') \
                        and all(e.get('path') == '/fluxscope/app.js' for e in events if e.get('status', 0) >= 400)
                    if not known:
                        raise
                    row['known_product_issue'] = 'https://github.com/jimjury/FluxScope-Hub/issues/30'
                    print('KNOWN PRODUCT FAIL firefox F01: #30; strict case remains FAIL', flush=True)
                finally:
                    evidence.save()
                if row['status'] == 'PASS':
                    print('PASS ' + engine + ' ' + name + ' ' + json.dumps(result), flush=True)
    finally:
        server.shutdown()
        server.server_close()
    print('PASS TOOL VALIDATION: inspect report for strict product FAIL/known issue; no hardware contacted')


if __name__ == '__main__':
    main()
