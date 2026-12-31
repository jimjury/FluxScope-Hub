"""Read-only import of current published experiment assets; never imports archives."""
import csv
import hashlib
import json
import shutil
import zipfile
from pathlib import Path
from app.storage import CODE_ROOT, ROOT, VERSION, archive, catalog, read_json, sha, snapshot, uid, write_json

FEATURES = ['Voltage_V', 'Current_A', 'T']
GROUP_FEATURES = {'V': FEATURES[:1], 'VI': FEATURES[:2], 'VT': [FEATURES[0], FEATURES[2]], 'VIT': FEATURES}


def records(p):
    with Path(p).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def bundle(source):
    first = source / 'SOC_FirstDataset'
    lg = source / 'SOC_CrossDataset1_to_LG'
    if not (first / 'CONFIG_INDEX.json').exists() or not (lg / 'DEFAULT_TRANSFER.json').exists():
        raise ValueError('source-root must contain SOC_FirstDataset and SOC_CrossDataset1_to_LG')
    run = ROOT / 'runs' / ('BUNDLE_' + uid())
    run.mkdir(parents=True)
    cat = {'version': VERSION, 'created': uid(), 'models': [], 'weights': [], 'datasets': []}
    manifest = []
    models = {}

    def copy(src, rel):
        src = Path(src)
        if not src.is_file():
            raise FileNotFoundError(str(src))
        dest = ROOT / rel
        digest = sha(src)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy2(str(src), str(dest))
        elif sha(dest) != digest:
            archive(dest, 'bundle_replace')
            shutil.copy2(str(src), str(dest))
        manifest.append({'source': str(src.resolve()), 'path': rel, 'sha256': digest, 'bytes': src.stat().st_size})
        return rel

    def asset(src, kind='weights'):
        return copy(src, 'library/' + kind + '/' + sha(src) + Path(src).suffix)

    def model(name='GRU', features=None):
        features = features or FEATURES
        key = name + '_' + '_'.join(features)
        if key not in models:
            item = {'id': key, 'name': name + ' · ' + '/'.join(features), 'architecture': name,
                    'adapter': 'builtin', 'features': features, 'output_factor': 100,
                    'outputs': [{'id': 'SOC', 'label': 'SOC', 'unit': '%', 'factor': 100}],
                    'output_unit': '%', 'description': '单步状态递推' if name in ['GRU', 'LSTM', 'BiLSTM'] else '完整历史前缀重算（计算量随历史增长）'}
            models[key] = item
            cat['models'].append(item)
        return key

    for dataset, folder, prefix in [('first', first, 'data'), ('lg', lg, 'data/target')]:
        for domain in sorted((folder / prefix / 'raw_csv').iterdir()):
            if not domain.is_dir() or not (folder / prefix / 'scalers' / domain.name / 'scaler.json').is_file():
                continue
            scaler = copy(folder / prefix / 'scalers' / domain.name / 'scaler.json',
                          'library/scalers/' + dataset + '/' + domain.name + '.json')
            for p in sorted(domain.glob('*.csv')):
                if p.stem.startswith(('Cycle', 'Mixed')):
                    continue
                for kind, sub in [('raw', 'raw_csv'), ('normalized', 'norm_csv')]:
                    src = folder / prefix / sub / domain.name / p.name
                    if not src.exists():
                        continue
                    rel = copy(src, 'library/data/' + dataset + '/' + kind + '/' + domain.name + '/' + p.name)
                    with src.open(encoding='utf-8-sig', newline='') as f:
                        reader = csv.reader(f)
                        headers = next(reader)
                        count = sum(1 for _ in reader)
                    cat['datasets'].append({'id': dataset + '/' + domain.name + '/' + p.stem + '/' + kind,
                        'name': ('Panasonic' if dataset == 'first' else 'LG HG2') + ' · ' + domain.name + '°C · ' + p.stem,
                        'dataset_name': 'Panasonic' if dataset == 'first' else 'LG HG2',
                        'dataset': dataset, 'temperature': domain.name, 'condition': p.stem,
                        'kind': kind, 'path': rel, 'scaler': scaler, 'rows': count, 'columns': headers,
                        'warmup': 31 if dataset == 'first' else 0, 'target': 'SOC', 'time': 'Step_Runtime_sec', 'target_factor': 100})

    def add(folder, rows, collection, dataset, name='GRU', config_base=None):
        for row in rows:
            arch = row.get('model') or name
            features = GROUP_FEATURES.get(row.get('group'), FEATURES)
            mid = model(arch, features)
            weight = row.get('checkpoint_path') or row.get('weight') or row.get('checkpoint')
            src = folder / weight
            path = asset(src)
            expected = row.get('checkpoint_sha256')
            if expected and expected != sha(src):
                raise ValueError('Published SHA mismatch: ' + str(src))
            temp = str(row.get('temperature', '25'))
            cond = row.get('condition', '*')
            method = row.get('method_id') or row.get('selection') or row.get('group') or ''
            epoch = row.get('epoch', '')
            source_key = collection + '|' + temp + '|' + cond + '|' + mid + '|' + str(method) + '|' + str(row.get('initial_length', ''))
            wid = hashlib.sha256(source_key.encode()).hexdigest()[:20]
            cfg = row.get('config_path') or row.get('config')
            cp = folder / cfg if cfg else None
            config = asset(cp, 'configs') if cp and cp.is_file() else None
            scaler = 'library/scalers/' + dataset + '/' + temp + '.json'
            if not (ROOT / scaler).is_file():
                raise ValueError('Missing bundled scaler ' + scaler)
            label = collection.replace('final8', 'Bottleneck-level').replace('GRU128', 'GRU-level')
            cat['weights'].append({'id': wid, 'model_id': mid, 'collection': label, 'dataset': dataset,
                'temperature': temp, 'condition': cond, 'epoch': epoch, 'method': method,
                'name': label + ' · ' + temp + '°C · ' + cond,
                'path': path, 'sha256': sha(src), 'config': config, 'scaler': scaler,
                'warmup': int(row.get('common_start_row') or row.get('row_start') or row.get('evaluation_start_row') or (31 if dataset == 'first' else 0)),
                'reference_RMSE': row.get('RMSE_pp') or row.get('metrics', {}).get('RMSE_pp'),
                'reference_MAE': row.get('MAE_pp') or row.get('metrics', {}).get('MAE_pp'),
                'source': str(src.resolve())})

    for folder, collection, dataset in [(first, 'Panasonic · final8', 'first'), (lg, 'LG · final8', 'lg')]:
        add(folder, records(folder / 'evaluation/results/CURRENT/RESULT_INDEX.csv'), collection, dataset)
    f128 = first / 'all128_current'
    rows = list(read_json(f128 / 'configs/CONFIG_INDEX.json').values())
    add(f128, rows, 'Panasonic · GRU128', 'first')
    l128 = lg / 'all128_current'
    rows = read_json(l128 / 'configs/CONFIG_INDEX.json')
    if isinstance(rows, dict):
        rows = list(rows.values())
    # The independent LG config index uses full configs; resolve the published weight paths.
    cooked = []
    for item in rows:
        if isinstance(item, str):
            item = {'config': item}
        cfgpath = item.get('config') or item.get('config_path')
        cfg = read_json(l128 / cfgpath) if cfgpath else item
        if isinstance(cfg.get('checkpoint'), dict):
            cooked.append(dict(item, temperature=cfg['temperature'], condition=cfg['condition'],
                               checkpoint_path=cfg['checkpoint']['path'], epoch=cfg['checkpoint']['epoch']))
        else:
            cooked.append(item)
    add(l128, cooked, 'LG · GRU128', 'lg')
    specs = [('EncoderComparison_V1', 'results/RESULT_INDEX.csv', '六编码器'),
             ('TransferComparison_V2', 'RESULT_INDEX.csv', '迁移对比 · final8'),
             ('TransferComparison_GRU-level_V2', 'RESULT_INDEX.csv', '迁移对比 · GRU128'),
             ('input_duibi_V7', 'results/ALL_RESULT_INDEX.csv', '输入组合 · final8'),
             ('input_duibi_V7/GRU-level_V7', 'results/ALL_RESULT_INDEX.csv', '输入组合 · GRU128'),
             ('LengthSize_V5', 'results/RESULT_INDEX.csv', '起始长度')]
    for sub, index, title in specs:
        folder = first / 'experiment' / sub
        add(folder, records(folder / index), title, 'first')
    copy(first / 'experiment/EncoderComparison_V1/code/src/models.py', 'models/encoder_models.py')
    # Preserve current imported resources when re-bundling.
    previous = catalog()
    other_models={x['id'] for x in previous.get('models',[]) if x.get('task_profile',{}).get('id','soc')!='soc'}
    for key in ['models', 'weights', 'datasets']:
        ids = {x['id'] for x in cat[key]}
        cat[key].extend(x for x in previous.get(key, []) if x['id'] not in ids and (x.get('imported') or
            (key=='models' and x['id'] in other_models) or (key=='weights' and x.get('model_id') in other_models) or
            (key=='datasets' and x.get('task_profile',{}).get('id','soc')!='soc')))
    archive(ROOT / 'config/catalog.json', 'catalog')
    write_json(ROOT / 'config/catalog.json', cat)
    write_json(ROOT / 'manifest/BUNDLED_ASSETS.json', manifest)
    snapshot(run / 'snapshot')
    result = {'models': len(cat['models']), 'weight_records': len(cat['weights']),
              'unique_weight_files': len(list((ROOT / 'library/weights').glob('*'))),
              'datasets': len(cat['datasets']), 'files': len(manifest), 'source_root': str(source.resolve())}
    write_json(run / 'SUMMARY.json', result)
    print(json.dumps(result, ensure_ascii=True))


def check():
    c = catalog()
    issues = []
    for row in c['weights']:
        p = ROOT / row['path']
        if not p.is_file() or sha(p) != row['sha256']:
            issues.append(row['id'])
    for row in c['datasets']:
        if not (ROOT / row['path']).is_file():
            issues.append(row['id'])
    result = {'status': 'PASS' if not issues else 'FAIL', 'issues': issues,
              'models': len(c['models']), 'weights': len(c['weights']), 'datasets': len(c['datasets'])}
    write_json(ROOT / 'reports/ASSET_CHECK.json', result)
    print(json.dumps(result))
    if issues:
        raise RuntimeError('Asset validation failed')


def package():
    dest = ROOT / 'packages' / ('FluxScope_' + VERSION + '_' + uid() + '.zip')
    dest.parent.mkdir(parents=True, exist_ok=True)
    included = ['app', 'models', 'web', 'config', 'AGENT', 'manifest', 'docs', 'tests', 'browser', 'site']
    with zipfile.ZipFile(str(dest), 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for folder in included:
            base=ROOT if folder in ('config','manifest') else CODE_ROOT
            for p in (base / folder).rglob('*'):
                if p.is_file() and not {'__pycache__', 'node_modules'}.intersection(p.parts):
                    z.write(str(p), 'FluxScope/' + p.relative_to(base).as_posix())
        export_tool = CODE_ROOT / 'tools/export_browser_model.py'
        if export_tool.is_file():
            z.write(str(export_tool), 'FluxScope/tools/export_browser_model.py')
        # Export only registered resources, not orphan uploads or archived replacements.
        registered = set()
        c = catalog()
        for collection in ['models', 'weights', 'datasets']:
            for item in c[collection]:
                for key in ['path', 'scaler', 'config', 'plugin_path']:
                    value = item.get(key)
                    if value and value.startswith('library/'):
                        registered.add(value)
        for relative in sorted(registered):
            p = ROOT / relative
            if not p.is_file():
                raise FileNotFoundError('Registered asset is missing: ' + relative)
            z.write(str(p), 'FluxScope/' + relative)
        for name in ['main.py', 'START.cmd', 'README.md', 'requirements.txt', 'AGENTS.md', '.gitignore']:
            p = CODE_ROOT / name
            if p.exists():
                z.write(str(p), 'FluxScope/' + name)
    return dest
