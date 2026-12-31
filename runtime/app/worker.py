"""Isolated inference process. Started only by the chosen interpreter."""
import csv
import json
import os
import math
import hashlib
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.storage import ROOT, local, read_json, sha, write_json
from app.run_lock import RunLock


def process_memory():
    try:
        import psutil
        return psutil.Process().memory_info().rss / 1024 ** 2
    except ImportError:
        if sys.platform == 'win32':
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [(k, ctypes.c_size_t) for k in ['peak', 'working', 'quota_peak_paged', 'quota_paged', 'quota_peak_nonpaged', 'quota_nonpaged', 'pagefile', 'peak_pagefile']]
            c = Counters()
            c.cb = ctypes.sizeof(c)
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            ok = ctypes.WinDLL('psapi').GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb)
            return c.working / 1024 ** 2 if ok else None
        try:
            import resource
            v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return v / (1024 ** 2 if sys.platform == 'darwin' else 1024)
        except ImportError:
            return None


def _truncate_incomplete_jsonl(path):
    """Discard only a torn final record; retain every complete checkpoint."""
    if not path.is_file():
        return
    with path.open('r+b') as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        if not size:
            return
        stream.seek(size - 1)
        if stream.read(1) == b'\n':
            return
        pos = size
        while pos:
            start = max(0, pos - 65536)
            stream.seek(start)
            block = stream.read(pos - start)
            found = block.rfind(b'\n')
            if found >= 0:
                stream.truncate(start + found + 1)
                return
            pos = start
        stream.truncate(0)


def _same_value(actual, expected):
    if actual is None or expected is None:
        return actual is None and expected is None
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    try:
        return math.isclose(float(actual), float(expected), rel_tol=2e-5, abs_tol=1e-6)
    except (TypeError, ValueError):
        return actual == expected


def _rebuild_predictions_csv(events_path, csv_path, headers):
    temp = csv_path.with_suffix('.csv.rebuild')
    with temp.open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        with events_path.open('r', encoding='utf-8') as events:
            for line in events:
                event = json.loads(line)
                writer.writerow({key: event.get(key) for key in headers})
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, csv_path)


def run(request_path):
    started = time.perf_counter()
    request_path = Path(request_path)
    out = request_path.parent
    heartbeat_path = out / 'worker.heartbeat'
    heartbeat_path.touch()
    request = read_json(request_path)
    previous_runtime = read_json(out / 'runtime.json', {}) or {}
    started_at = previous_runtime.get('started_at') or time.time()
    import numpy as np
    try:
        import torch
    except ImportError:
        torch = None
        if request['model'].get('adapter', 'builtin') in ['builtin', 'torchscript']:
            raise ValueError('Selected environment needs PyTorch for this model')
    from app.adapters import create
    from app.dataio import prepare
    from app.contract import output_specs, output_values
    if torch is not None:
        torch.set_num_threads(max(1, min(16, int(request.get('threads', 1)))))
        torch.manual_seed(42)
    model = request['model']
    if request.get('experiment_context_sha256') and sha(local(request['data_path']))!=request['experiment_context_sha256']:
        raise ValueError('Original experiment data changed after registration')
    if request.get('data_sha256') and sha(local(request['data_path']))!=request['data_sha256']:raise ValueError('Data changed after submission')
    for resource in request.get('manifest',{}).get('resources',[]):
        if resource.get('role')=='scaler' and resource.get('sha256')!=sha(local(request['scaler_path'])):raise ValueError('Training scaler changed after submission')
    weight = local(request['weight_path'])
    expected = request.get('weight_sha256')
    digest = sha(weight)
    if expected and digest != expected:
        raise ValueError('Weight SHA changed since registration')
    device = request.get('device', 'cpu')
    if device == 'auto':
        device = 'cuda' if torch is not None and torch.cuda.is_available() else 'cpu'
    if device == 'cuda' and request['model'].get('adapter', 'builtin') in ['builtin', 'torchscript'] and (torch is None or not torch.cuda.is_available()):
        raise ValueError('CUDA is unavailable in the selected environment')
    data_started = time.perf_counter()
    x, physical, true, times, original_rows, axis, experiment = prepare(request, model, with_chart_axis=True, with_experiment=True)
    data_seconds = time.perf_counter() - data_started
    load_started = time.perf_counter()
    predictor = create(model, weight, device)
    track_cuda = device == 'cuda' and torch is not None and torch.cuda.is_available()
    if track_cuda:
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
    load_seconds = time.perf_counter() - load_started
    baseline_memory = process_memory()
    peak_memory = baseline_memory
    warmup = int(request.get('warmup', 0))
    if warmup < 0:
        raise ValueError('Warmup must be non-negative')
    specs = output_specs(model)
    explicit = 'outputs' in model
    first = specs[0]['id']
    targets = true if isinstance(true, dict) else ({} if true is None else {first: true})
    info = {'status': 'running', 'total': len(x), 'original_rows': original_rows,
            'data_seconds': data_seconds, 'model_load_seconds': load_seconds,
            'python': sys.executable, 'torch': torch.__version__ if torch is not None else None, 'numpy': np.__version__,
            'device': device, 'pid': os.getpid(), 'warmup': warmup, 'features': model['features'],
            'weight_sha256': digest, 'baseline_memory_MiB': baseline_memory,
            'output_unit': specs[0]['unit'], 'outputs': specs, 'started_at': started_at}
    input_hashes = {
        'request': hashlib.sha256(json.dumps(request, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest(),
        'model': hashlib.sha256(json.dumps(model, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest(),
        'data': sha(local(request['data_path'])), 'weight': digest,
    }
    if request.get('scaler_path'):
        input_hashes['scaler'] = sha(local(request['scaler_path']))
    if model.get('plugin_path'):
        input_hashes['plugin'] = sha(local(model['plugin_path']))
    events_path = out / 'events.jsonl'
    csv_path = out / 'predictions.csv'
    resuming = events_path.is_file() and events_path.stat().st_size > 0 and not (out / 'summary.json').exists()
    if resuming:
        saved_hashes = read_json(out / 'INPUT_SHA256.json', {}) or {}
        if saved_hashes != input_hashes:
            raise ValueError('RESUME_INPUT_CHANGED: data, weight, scaler, adapter or request changed')
        _truncate_incomplete_jsonl(events_path)
    write_json(out / 'INPUT_SHA256.json', input_hashes)
    write_json(out / 'runtime.json', info)
    headers = ['row', 'time', 'prediction', 'truth', 'error', 'is_scored', 'inference_ms', 'memory_MiB']
    fields = ('prediction', 'truth', 'error', 'is_scored')
    target_headers = [f"output.{spec['id']}.{field}" for spec in specs for field in fields] if explicit else []
    if axis is not None:
        headers.append('axis_x')
    if experiment is not None:
        headers += ['group','sample_key','display_row']
    headers += target_headers
    names = model['features']
    feature_headers = [f'input.{j+1}.{name}' for j, name in enumerate(names)] if explicit or set(names) & set(headers) else names
    headers += feature_headers
    elapsed_times = []
    totals = {spec['id']: [0., 0., 0] for spec in specs}
    count = 0
    control_path = out / 'control.json'
    stop = False
    current_memory = baseline_memory
    if resuming:
        with events_path.open('r', encoding='utf-8') as saved:
            for line in saved:
                if not line.endswith('\n'):
                    raise ValueError('RESUME_EVENT_TORN')
                event = json.loads(line)
                if event.get('row') != count or count >= len(x):
                    raise ValueError('RESUME_EVENT_SEQUENCE')
                if experiment is not None and any(event.get(k)!=v for k,v in experiment[count].items()):
                    raise ValueError('RESUME_EXPERIMENT_KEY_MISMATCH')
                if not _same_value(event.get('time'), times[count]):
                    raise ValueError('RESUME_TIME_MISMATCH')
                recorded=event.get('features')
                if not isinstance(recorded,list) or len(recorded)!=len(feature_headers) or any(not _same_value(a,b) for a,b in zip(recorded,physical[count])):
                    raise ValueError('RESUME_FEATURE_MISMATCH')
                if axis is not None and not _same_value(event.get('axis_x'),axis[count]):
                    raise ValueError('RESUME_AXIS_MISMATCH')
                if any(not _same_value(event.get(key),physical[count,j]) for j,key in enumerate(feature_headers)):
                    raise ValueError('RESUME_CSV_FEATURE_MISMATCH')
                values = output_values(predictor.predict_one(x[count]), specs)
                outcomes = {}
                for j, spec in enumerate(specs):
                    key = spec['id']
                    value = float(values[j]) * spec['factor']
                    y = float(targets[key][count]) if key in targets else None
                    error = None if y is None else value - y
                    is_scored = error is not None and count >= warmup
                    tally = totals[key]
                    if is_scored:
                        tally[0] += error * error
                        tally[1] += abs(error)
                        tally[2] += 1
                    squared, absolute, scored = tally
                    outcomes[key] = dict(prediction=value, truth=y, error=error, is_scored=is_scored,
                                         rmse=(squared / scored) ** .5 if scored else None,
                                         mae=absolute / scored if scored else None, scored=scored)
                    saved_output = (event.get('outputs') or {}).get(key, event if key == first else {})
                    for field in ('prediction', 'truth', 'error', 'is_scored'):
                        if not _same_value(saved_output.get(field), outcomes[key][field]):
                            raise ValueError('RESUME_OUTPUT_MISMATCH: replayed model output differs from saved row')
                primary = outcomes[first]
                for field in ('prediction', 'truth', 'error', 'is_scored'):
                    if not _same_value(event.get(field), primary[field]):
                        raise ValueError('RESUME_PRIMARY_MISMATCH')
                elapsed_times.append(float(event.get('inference_ms') or 0))
                current_memory = event.get('memory_MiB', current_memory)
                saved_peak = event.get('memory_peak_MiB')
                if saved_peak is not None:
                    peak_memory = max(peak_memory or 0, float(saved_peak))
                count += 1
        _rebuild_predictions_csv(events_path, csv_path, headers)
    info['resumed_from_points'] = count
    write_json(out / 'runtime.json', info)
    last_heartbeat = [0.0]
    def heartbeat(force=False):
        now = time.monotonic()
        if force or now - last_heartbeat[0] >= 2:
            heartbeat_path.touch()
            last_heartbeat[0] = now
    heartbeat(True)
    csv_mode = 'a' if resuming else 'w'
    with csv_path.open(csv_mode, newline='', encoding=('utf-8' if resuming else 'utf-8-sig')) as cf, events_path.open('a' if resuming else 'w', encoding='utf-8') as ef:
        writer = csv.DictWriter(cf, fieldnames=headers)
        if not resuming:
            writer.writeheader()
        replay_start = time.perf_counter()
        fast_budget = 0.
        fast_mode = None
        for i in range(count, len(x)):
            point_work_started = time.perf_counter()
            vector = x[i]
            control = read_json(control_path, {})
            while control.get('paused') and not control.get('stop'):
                time.sleep(.05)
                heartbeat()
                control = read_json(control_path, {})
                point_work_started = time.perf_counter()
            if control.get('stop'):
                stop = True
                break
            if track_cuda:
                torch.cuda.synchronize()
            point_started = time.perf_counter()
            values = output_values(predictor.predict_one(vector), specs)
            if track_cuda:
                torch.cuda.synchronize()
            dt = (time.perf_counter() - point_started) * 1000
            elapsed_times.append(dt)
            if i % 16 == 0 or i == len(x) - 1:
                current_memory = process_memory()
                if current_memory is not None:
                    peak_memory = max(peak_memory or 0, current_memory)
            outcomes = {}
            for j, spec in enumerate(specs):
                key = spec['id']
                value = float(values[j]) * spec['factor']
                y = float(targets[key][i]) if key in targets else None
                error = None if y is None else value - y
                if not np.isfinite(value) or error is not None and not np.isfinite(error):
                    raise ValueError(f'第{i+1}条数据，输出「{key}」或误差不是有限数值。')
                is_scored = error is not None and i >= warmup
                tally = totals[key]
                if is_scored:
                    tally[0] += error * error
                    tally[1] += abs(error)
                    tally[2] += 1
                    if not np.isfinite(tally[:2]).all():
                        raise ValueError(f'输出「{key}」误差累计溢出。请检查量纲及倍率。')
                squared, absolute, scored = tally
                outcomes[key] = dict(prediction=value, truth=y, error=error, is_scored=is_scored,
                                     rmse=(squared / scored) ** .5 if scored else None,
                                     mae=absolute / scored if scored else None, scored=scored)
            primary = outcomes[first]
            point = {'row': i, 'time': float(times[i]), **{k: primary[k] for k in fields},
                     'inference_ms': dt, 'memory_MiB': current_memory}
            if experiment is not None:
                point.update(experiment[i])
            if axis is not None:
                point['axis_x'] = float(axis[i])
            if explicit:
                for key, result in outcomes.items():
                    point.update({f'output.{key}.{k}': result[k] for k in fields})
            for j, name in enumerate(feature_headers):
                point[name] = float(physical[i, j])
            writer.writerow(point)
            point.update({k: primary[k] for k in ('rmse', 'mae', 'scored')})
            if explicit:
                point['outputs'] = outcomes
            point.update(features=[float(v) for v in physical[i]], memory_peak_MiB=peak_memory)
            ef.write(json.dumps(point, ensure_ascii=True, allow_nan=False) + '\n')
            ef.flush()
            heartbeat()
            if (i + 1) % 32 == 0:
                os.fsync(ef.fileno())
            if i % 128 == 0:
                cf.flush()
            count += 1
            speed = control.get('speed', '1')
            if fast_mode != speed:
                fast_budget = 0.
                fast_mode = speed
            delay = 0.
            if speed == 'max70' and i < len(x) - 1:
                # Include the same compute, output and checkpoint work as max;
                # pacing never enters the model's inference timing above.
                fast_budget += (time.perf_counter() - point_work_started) * 3 / 7
                if fast_budget >= .012:
                    delay, fast_budget = fast_budget, 0.
            elif speed != 'max' and i < len(x) - 1:
                numeric_speed = float(speed)
                if numeric_speed <= 0 or not np.isfinite(numeric_speed):
                    raise ValueError('Playback speed must be positive, max70 or max')
                delay = max(0., float(times[i + 1] - times[i])) / numeric_speed
            if delay:
                # Speed, pause and stop controls are responsive even during long gaps.
                until = time.perf_counter() + delay
                while time.perf_counter() < until:
                    time.sleep(min(.04, max(0, until - time.perf_counter())))
                    changed = read_json(control_path, {})
                    if changed.get('paused') or changed.get('stop') or changed.get('speed') != control.get('speed'):
                        break
        cf.flush();os.fsync(cf.fileno())
        ef.flush();os.fsync(ef.fileno())
    arr = np.asarray(elapsed_times)
    def metrics(tally):
        squared, absolute, scored = tally
        return dict(scored=scored, RMSE=(squared / scored) ** .5 if scored else None,
                    MAE=absolute / scored if scored else None)
    summary = dict(info, status='stopped' if stop else 'completed', processed=count, **metrics(totals[first]),
        target_metrics={key: metrics(tally) for key, tally in totals.items()},
        replay_wall_seconds=time.perf_counter() - replay_start, total_wall_seconds=max(0., time.time() - started_at),
        inference_total_seconds=float(arr.sum() / 1000) if len(arr) else 0,
        inference_mean_ms=float(arr.mean()) if len(arr) else None,
        inference_min_ms=float(arr.min()) if len(arr) else None,
        inference_max_ms=float(arr.max()) if len(arr) else None,
        inference_p50_ms=float(np.percentile(arr, 50)) if len(arr) else None,
        inference_p95_ms=float(np.percentile(arr, 95)) if len(arr) else None,
        inference_p99_ms=float(np.percentile(arr, 99)) if len(arr) else None,
        inference_first_ms=float(arr[0]) if len(arr) else None,
        points_per_compute_second=float(len(arr) * 1000 / arr.sum()) if len(arr) and arr.sum() else None,
        memory_peak_MiB=peak_memory, memory_final_MiB=process_memory(),
        memory_sampling='worker RSS sampled every 16 points; includes interpreter/model/data, not browser; may miss short spikes',
        cuda_peak_allocated_MiB=torch.cuda.max_memory_allocated() / 1024 ** 2 if track_cuda else None,
        timing_scope='predict_one including tensor conversion/device transfer/state update/output retrieval; CUDA synchronized; excludes file loading, normalization, metrics, disk, UI, pauses and playback waiting',
        first_point_included=True, state_reset='once at start; warmup points are inferred but excluded from RMSE/MAE')
    if experiment is not None:
        from app.group_metrics import aggregate
        with events_path.open(encoding='utf-8') as stream:
            grouped = aggregate((json.loads(line) for line in stream), request['group_selection'])
        summary['pooled_metrics'] = {k: summary[k] for k in ['RMSE', 'MAE', 'scored']}
        summary.update(grouped)
        summary['target_metrics'][first] = {k: summary[k] for k in ['RMSE', 'MAE', 'MAPE', 'scored']}
        summary['state_reset'] = 'independent rows; saved preprocessing; original scored samples only'
    write_json(out / 'summary.json', summary)
    (out / 'report.html').write_text(report(summary), encoding='utf-8')
    if callable(getattr(predictor, 'close', None)):
        predictor.close()
    print(json.dumps({'status': summary['status'], 'processed': count, 'RMSE': summary['RMSE'], 'MAE': summary['MAE']}), flush=True)


def report(summary):
    import html
    rows = ''.join('<tr><td>' + html.escape(str(k)) + '</td><td>' + html.escape(str(v)) + '</td></tr>' for k, v in summary.items())
    return '<!doctype html><meta charset="utf-8"><title>FluxScope run report</title><style>body{font:16px Segoe UI;margin:40px;color:#173a37}table{border-collapse:collapse}td{padding:10px;border-bottom:1px solid #ddd;max-width:760px;overflow-wrap:anywhere}</style><h1>FluxScope · inference report</h1><p>Recorded values, unrounded. See predictions.csv and request.json for complete provenance.</p><table>' + rows + '</table>'


if __name__ == '__main__':
    request_path = Path(sys.argv[1])
    try:
        if len(sys.argv) > 2 and sys.argv[2] == '--preview':
            from app.dataio import chart_preview, preview
            req = read_json(request_path)
            if req.get('quality'):
                from app.dataio import quality
                result=quality(local(req['data_path']),req.get('format'),required=req.get('features',[]),mapping=req.get('mapping'),time_column=req.get('time_column',''),group_selection=req.get('group_selection'))
            else:
                inspect = chart_preview if req.get('chart_preview') is True else preview
                result=inspect(local(req['data_path']), req.get('format'))
            write_json(request_path.parent / 'preview.json', result)
        else:
            with RunLock(ROOT / 'runs' / '.compute.lock'), RunLock(request_path.parent / '.worker.lock'):
                run(request_path)
    except Exception as exc:
        if str(exc)=='WORKER_LOCK_BUSY':
            sys.exit(75)
        diagnostic={}
        try:
            from app.diagnostics import exception_fields
            diagnostic=exception_fields(exc)
        except Exception:pass
        write_json(request_path.parent / 'failure.json', {'status': 'failed', 'error': str(exc), 'traceback': traceback.format_exc(), 'diagnostic':diagnostic})
        traceback.print_exc()
        sys.exit(1)
