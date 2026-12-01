"""Exercise real upload/import/extension routes with explicitly synthetic fixtures."""
import json
from pathlib import Path
import sys
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.storage import archive, catalog, uid, write_json
BASE = 'http://127.0.0.1:8879'
TOKEN = ''


def api(path, value=None):
    data = None if value is None else json.dumps(value).encode()
    req = urllib.request.Request(BASE + path, data, headers={'Content-Type': 'application/json', 'X-Flux-Token': TOKEN})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def upload(name, data):
    req = urllib.request.Request(BASE + '/api/upload?name=' + urllib.parse.quote(name), data, headers={'X-Flux-Token': TOKEN})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def wait(run_id):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        r = api('/api/run?id=' + run_id)
        if r['status'] in ['completed', 'stopped', 'failed', 'interrupted']:
            return r
        time.sleep(.1)
    raise AssertionError('Extension run timeout')


def main():
    import pandas as pd
    import numpy as np
    import torch
    global TOKEN
    TOKEN = api('/api/bootstrap')['token']
    ids = {'models': set(), 'weights': set(), 'datasets': set()}
    results = []
    out = ROOT / 'ad_hoc' / ('extension_check_' + uid())
    out.mkdir(parents=True)
    try:
        table = pd.DataFrame({'clock': [0., .1, .2, .3], 'a': [1., 2., 3., 4.],
                              'b': [2., 3., 4., 5.], 'c': [3., 4., 5., 6.]})
        data = upload('extension_fixture.json', table.to_json(orient='records').encode())
        p = api('/api/preview', {'python': sys.executable, 'data_path': data['path']})
        d = api('/api/import-data', {'path': data['path'], 'name': 'TEST_ONLY_EXTENSION_FIXTURE',
                                     'kind': 'normalized', 'columns': p['columns'], 'rows': p['rows']})
        ids['datasets'].add(d['id'])
        traced = torch.jit.trace(torch.nn.Linear(3, 1, bias=False).eval(), torch.zeros(1, 1, 3))
        with torch.no_grad():
            traced.weight.fill_(1)
        path = out / 'fixture.ts'
        import io
        buffer = io.BytesIO()
        torch.jit.save(traced, buffer)
        path.write_bytes(buffer.getvalue())
        w = upload('extension_fixture.ts', path.read_bytes())
        fixture_plugin = """import json
def create(context):
    factor=json.load(open(context['weight']))['factor']
    class Predictor:
        def predict_one(self, vector):
            return float(sum(vector))*factor
    return Predictor()
"""
        plugin = upload('extension_adapter.py', fixture_plugin.encode())
        plugin_weight = upload('extension_fixture.json', b'{"factor":2}')
        for kind, weight, module, multiplier in [('torchscript', w, None, 1.), ('python', plugin_weight, plugin, 2.)]:
            registered = api('/api/import-model', {'name': 'TEST_ONLY_' + kind, 'adapter': kind,
                'features': 'a,b,c', 'weight_path': weight['path'], 'plugin_path': module['path'] if module else None,
                'output_factor': 1, 'output_unit': 'unit', 'warmup': 0})
            ids['models'].add(registered['model']['id'])
            ids['weights'].add(registered['weight']['id'])
            req = {'python': sys.executable, 'model_id': registered['model']['id'], 'weight_id': registered['weight']['id'],
                   'dataset_id': d['id'], 'input_kind': 'normalized', 'mapping': {'a': 'a', 'b': 'b', 'c': 'c'},
                   'target_column': '', 'time_column': 'clock', 'warmup': 0, 'speed': 'max',
                   'device': 'cpu', 'threads': 1, 'trusted_model': True}
            run = api('/api/start', req)
            info = wait(run['id'])
            assert info['status'] == 'completed', info.get('failure')
            assert info['summary']['RMSE'] is None and info['summary']['MAE'] is None
            f = pd.read_csv(ROOT / 'runs' / run['id'] / 'predictions.csv')
            assert np.allclose(f.prediction.to_numpy(), table[['a', 'b', 'c']].sum(axis=1).to_numpy() * multiplier)
            results.append({'adapter': kind, 'status': 'PASS', 'no_label_metrics_null': True, 'run': run['id']})
        # Attach a replacement weight as a new version, then archive its registration.
        m = registered['model']
        extra = api('/api/import-model', {'existing_model_id': m['id'], 'name': 'unused',
            'adapter': 'python', 'plugin_path': plugin['path'], 'features': 'a,b,c',
            'weight_path': plugin_weight['path'], 'output_factor': 1, 'output_unit': 'unit', 'warmup': 0})
        ids['weights'].add(extra['weight']['id'])
        assert extra['model']['id'] == m['id']
        archived = api('/api/archive-weight', {'id': extra['weight']['id']})
        assert archived['files_preserved'] is True
        write_json(ROOT / 'reports/EXTENSION_VALIDATION.json', {'status': 'PASS', 'tests': results,
            'existing_model_new_weight': True, 'archive_preserves_files': True,
            'fixtures_are_synthetic_and_excluded_from_active_catalog': True})
        print(json.dumps({'status': 'PASS', 'tests': results, 'versioned_weight_and_archive': True}), flush=True)
    finally:
        # Remove only registrations created by this test; preserve all unrelated resources.
        c = catalog()
        archive(ROOT / 'config/catalog.json', 'test_registration_cleanup')
        for key in ids:
            c[key] = [v for v in c[key] if v['id'] not in ids[key]]
        write_json(ROOT / 'config/catalog.json', c)


if __name__ == '__main__':
    main()
