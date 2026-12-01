"""End-to-end real inference, controls, no-label import and independent metrics."""
import json
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.storage import write_json
BASE = 'http://127.0.0.1:8879'
TOKEN = ''


def api(path, value=None):
    raw = None if value is None else json.dumps(value).encode()
    r = urllib.request.Request(BASE + path, raw, headers={'Content-Type': 'application/json', 'X-Flux-Token': TOKEN})
    with urllib.request.urlopen(r, timeout=90) as f:
        return json.load(f)


def wait(run_id, limit=90):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        info = api('/api/run?id=' + run_id)
        if info['status'] in ['completed', 'failed', 'interrupted', 'stopped']:
            return info
        time.sleep(.15)
    raise AssertionError('Run did not complete')


def main():
    import numpy as np
    import pandas as pd
    global TOKEN
    boot = api('/api/bootstrap')
    TOKEN = boot['token']
    cat = boot['catalog']
    results = []
    for collection, temp, cond, ds in [
        ('Panasonic · final8', '-10', 'UDDS', 'first'),
        ('Panasonic · GRU128', '-20', 'LA92', 'first'),
        ('LG · final8', '-20', 'UDDS', 'lg'),
        ('LG · GRU128', '-20', 'UDDS', 'lg')]:
        w = next(w for w in cat['weights'] if w['collection'] == collection and w['temperature'] == temp and w['condition'] == cond)
        m = next(m for m in cat['models'] if m['id'] == w['model_id'])
        d = next(d for d in cat['datasets'] if d['id'] == ds + '/' + temp + '/' + cond + '/raw')
        req = {'python': sys.executable, 'model_id': m['id'], 'weight_id': w['id'], 'dataset_id': d['id'],
               'input_kind': 'raw', 'scaler_path': d['scaler'], 'mapping': {f: f for f in m['features']},
               'target_column': 'SOC', 'target_factor': 100, 'time_column': 'Step_Runtime_sec',
               'warmup': w['warmup'], 'speed': 'max', 'threads': 1, 'device': 'cpu'}
        run = api('/api/start', req)
        info = wait(run['id'])
        assert info['status'] == 'completed', info.get('failure')
        summary = info['summary']
        f = pd.read_csv(ROOT / 'runs' / run['id'] / 'predictions.csv')
        assert len(f) == d['rows']
        mask = f.is_scored
        error = (f.prediction - f.truth)[mask].to_numpy()
        rmse = float(np.sqrt(np.mean(error ** 2)))
        mae = float(np.mean(np.abs(error)))
        assert abs(rmse - summary['RMSE']) < 1e-10
        assert abs(mae - summary['MAE']) < 1e-10
        if w.get('reference_RMSE'):
            assert abs(rmse - float(w['reference_RMSE'])) < .002
        for key in ['inference_mean_ms', 'inference_min_ms', 'inference_max_ms', 'inference_p95_ms', 'memory_peak_MiB']:
            assert summary[key] is not None and summary[key] > 0, key
        assert summary['inference_total_seconds'] <= summary['replay_wall_seconds']
        assert summary['inference_min_ms'] <= summary['inference_mean_ms'] <= summary['inference_max_ms']
        assert (ROOT / 'runs' / run['id'] / 'snapshot/SHA256.json').is_file()
        results.append({'run': run['id'], 'collection': collection, 'rows': len(f), 'RMSE': rmse,
                        'MAE': mae, 'reference_RMSE': w.get('reference_RMSE'), 'summary': summary})
        print('FULL_CASE', collection, len(f), rmse, flush=True)
    # Stop after observed input; ensure a valid partial summary.
    req['speed'] = '.5'
    req['max_points'] = 12
    run = api('/api/start', req)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        response = api('/api/events?id=' + run['id'] + '&offset=0')
        if len(response['points']) >= 2:
            break
        time.sleep(.1)
    api('/api/control', {'id': run['id'], 'paused': True})
    time.sleep(.2)
    before = len(api('/api/events?id=' + run['id'] + '&offset=0')['points'])
    time.sleep(.6)
    after = len(api('/api/events?id=' + run['id'] + '&offset=0')['points'])
    assert after == before
    api('/api/control', {'id': run['id'], 'stop': True, 'paused': False})
    stopped = wait(run['id'])
    assert stopped['status'] == 'stopped' and 0 < stopped['summary']['processed'] < 12
    result = {'status': 'PASS', 'full_cases': results, 'pause_preserved_points': before,
              'stop_partial_points': stopped['summary']['processed']}
    write_json(ROOT / 'reports/API_VALIDATION.json', result)
    print('API_PASS', flush=True)


if __name__ == '__main__':
    main()
