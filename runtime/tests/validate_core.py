"""Meaningful asset/model/format/numeric checks. Only writes app-owned test output."""
import gc
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.storage import catalog, local, uid, write_json


def main():
    import numpy as np
    import pandas as pd
    import torch
    from app.adapters import create, state_dict, torch_load
    from app.dataio import load_table, prepare
    torch.set_num_threads(1)
    out = ROOT / 'ad_hoc' / ('core_check_' + uid())
    out.mkdir(parents=True)
    c = catalog()
    models = {m['id']: m for m in c['models']}
    seen = set()
    failures = []
    started = time.perf_counter()
    for w in c['weights']:
        key = (w['path'], w['model_id'])
        if key in seen:
            continue
        seen.add(key)
        try:
            predictor = create(models[w['model_id']], local(w['path']), 'cpu')
            for i in range(3):
                v = predictor.predict_one(np.full(len(models[w['model_id']]['features']), .2 + i * .01, np.float32))
                assert np.isfinite(v)
            del predictor
        except Exception as e:
            failures.append({'weight_id': w['id'], 'name': w['name'], 'error': str(e)})
    print('WEIGHT_LOAD', len(seen), 'FAILURES', len(failures), flush=True)
    write_json(out / 'weight_load.json', failures)
    # Compare a real 193-point prefix, including warmup, for every architecture/feature group.
    comparisons = []
    for mid, m in models.items():
        w = next(w for w in c['weights'] if w['model_id'] == mid)
        d = next(d for d in c['datasets'] if d['dataset'] == w['dataset'] and d['temperature'] == w['temperature'] and d['condition'] == w['condition'] and d['kind'] == 'normalized')
        req = {'data_path': d['path'], 'input_kind': 'normalized', 'target_column': 'SOC', 'target_factor': 100,
               'time_column': 'Step_Runtime_sec', 'max_points': 193}
        x, physical, y, t, _ = prepare(req, m)
        p = create(m, local(w['path']), 'cpu')
        single = np.asarray([p.predict_one(v) for v in x])
        net = p.net
        with torch.no_grad():
            if m['architecture'] in ['GRU', 'LSTM', 'BiLSTM']:
                full = net(torch.as_tensor(x)[None])[0][0].numpy()
            else:
                full = net(torch.as_tensor(x)[None])[0][0].numpy()
        delta = float(np.max(np.abs(single - full)))
        assert delta < 2e-5, (mid, delta)
        comparisons.append({'model': mid, 'points': len(x), 'max_difference_SOC': delta})
    # All supported table formats available in the selected environment.
    fixture = pd.DataFrame({'time': [0., 1., 2.], 'voltage': [4.1, 4., 3.9], 'label': [.9, .89, .88]})
    formats = []
    def check_file(name, writer, options=None):
        p = out / name
        writer(p)
        f = load_table(p, options)
        assert list(f.columns) == list(fixture.columns), (name, list(f.columns))
        assert np.allclose(f.to_numpy(float), fixture.to_numpy(float))
        formats.append(name)
    check_file('fixture.csv', lambda p: fixture.to_csv(p, index=False))
    check_file('fixture.tsv', lambda p: fixture.to_csv(p, sep='\t', index=False))
    check_file('fixture.json', lambda p: fixture.to_json(p, orient='records'))
    check_file('fixture.jsonl', lambda p: fixture.to_json(p, orient='records', lines=True))
    check_file('fixture.npy', lambda p: np.save(p, fixture.to_numpy()), {'array_columns': ','.join(fixture.columns)})
    check_file('fixture.npz', lambda p: np.savez(p, **{k: fixture[k].values for k in fixture.columns}))
    optional = {}
    for suffix, module, writer in [
        ('xlsx', 'openpyxl', lambda p: fixture.to_excel(p, index=False)),
        ('parquet', 'pyarrow', lambda p: fixture.to_parquet(p, index=False)),
        ('feather', 'pyarrow', lambda p: fixture.to_feather(p))]:
        try:
            __import__(module)
            check_file('fixture.' + suffix, writer)
            optional[suffix] = 'PASS'
        except ImportError:
            optional[suffix] = 'dependency not installed'
    # A source-only actual test with no labels; mapping and manual units.
    req = {'data_path': str((out / 'fixture.csv').relative_to(ROOT)), 'mapping': {'V': 'voltage'},
           'input_kind': 'normalized', 'target_column': '', 'time_column': 'time'}
    x, p, y, t, n = prepare(req, {'features': ['V']})
    assert y is None and x.shape == (3, 1) and n == 3
    bad = fixture.copy()
    bad.loc[1, 'voltage'] = np.nan
    bad.to_csv(out / 'bad.csv', index=False)
    req['data_path'] = str((out / 'bad.csv').relative_to(ROOT))
    try:
        prepare(req, {'features': ['V']})
        raise AssertionError('NaN was not rejected')
    except ValueError:
        pass
    result = {'status': 'PASS' if not failures else 'FAIL', 'loaded_weight_model_pairs': len(seen),
              'weight_failures': failures, 'causal_comparisons': comparisons,
              'format_tests': formats, 'optional': optional, 'nan_rejected': True,
              'unlabeled_mapping': True, 'elapsed_seconds': time.perf_counter() - started,
              'fixtures_are_synthetic_tests_not_experiment_results': True}
    write_json(ROOT / 'reports/CORE_VALIDATION.json', result)
    print(json.dumps(result, ensure_ascii=True), flush=True)
    if failures:
        sys.exit(1)


if __name__ == '__main__':
    main()
