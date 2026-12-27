"""Data-only health, reference validation and reproducible analysis; no inference."""
import hashlib
import json
import math
import re
from app.project_store import ProjectError, finite, label, pack


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def same_json(a,b):
    """JSON numbers compare by value across encoders; booleans retain their type."""
    if number(a) and number(b):return a==b
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(same_json(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(same_json(x,y) for x,y in zip(a,b))
    return a==b


def sha(value):
    if not isinstance(value, str) or re.fullmatch('[a-f0-9]{64}', value) is None:
        raise ProjectError('PROJECT_SHA_INVALID')
    return value


def validate_document(kind, value):
    if not isinstance(value, dict):
        raise ProjectError('PROJECT_DOCUMENT_INVALID')
    pack(value)
    if kind == 'instrument':
        from app.instruments import validate_profile
        validate_profile(value)
    elif kind == 'label':
        if value.get('format') != 'fluxscope.label.v1' or value.get('review') not in ('draft', 'reviewed', 'rejected'):
            raise ProjectError('PROJECT_LABEL_INVALID')
        label(value.get('category'), 80)
        sha(value.get('record_sha256'))
        if value.get('axis') not in ('row', 'sample_time', 'receive_time') or not number(value.get('start')) or not number(value.get('end')) or value['start'] > value['end']:
            raise ProjectError('PROJECT_LABEL_RANGE')
        if 'truth' in value and value['truth'] is not None and not number(value['truth']):
            raise ProjectError('PROJECT_LABEL_TRUTH')
        if not isinstance(value.get('group',''),str) or len(value.get('group',''))>512 or not isinstance(value.get('output_id'),str) or not value['output_id']:
            raise ProjectError('PROJECT_LABEL_SCOPE')
        if value.get('source_format','fluxscope.record-content.v1')!='fluxscope.record-content.v1':raise ProjectError('PROJECT_LABEL_SOURCE_FORMAT')
        if set(value)-{'format','review','category','record_sha256','source_format','axis','start','end','truth','note','group','output_id'}:
            raise ProjectError('PROJECT_DOCUMENT_FIELD_UNSUPPORTED')
        if len(str(value.get('note', ''))) > 2000:
            raise ProjectError('PROJECT_TEXT_LIMIT')
    elif kind == 'layout':
        if value.get('format') != 'fluxscope.analysis.v1' or value.get('mode') not in ('aligned', 'xy', 'derived'):
            raise ProjectError('PROJECT_ANALYSIS_INVALID')
        label(value.get('name'))
        if len(value.get('sources', [])) > 20:
            raise ProjectError('PROJECT_ANALYSIS_LIMIT')
        for source in value.get('sources', []):
            sha(source.get('sha256'))
            finite(source.get('offset_seconds', 0), -1e12, 1e12)
        for transform in value.get('transforms', []):
            validate_transform(transform)
    elif kind == 'health':
        validate_health(value)
    elif kind == 'admission':
        if value.get('status') not in ('pending', 'passed', 'failed', 'disabled'):
            raise ProjectError('PROJECT_ADMISSION_INVALID')
        sha(value.get('weight_sha256'))
    elif kind == 'alias':
        label(value.get('name'), 80)
        sha(value.get('weight_sha256'))
        if not value.get('admission_id') or not value.get('weight_id'):
            raise ProjectError('PROJECT_ALIAS_INVALID')


def validate_health(document):
    if document.get('format') != 'fluxscope.health.v1' or not isinstance(document.get('fields'), dict) or len(document['fields']) > 512:
        raise ProjectError('PROJECT_HEALTH_INVALID')
    for name, rule in document['fields'].items():
        label(name, 128)
        if not isinstance(rule, dict):
            raise ProjectError('PROJECT_HEALTH_INVALID')
        for k in ('minimum', 'maximum'):
            if k in rule and not number(rule[k]):
                raise ProjectError('PROJECT_HEALTH_RANGE')
        if 'minimum' in rule and 'maximum' in rule and rule['minimum'] > rule['maximum']:
            raise ProjectError('PROJECT_HEALTH_RANGE')
        if 'flat_run' in rule and (type(rule['flat_run']) is not int or not 2 <= rule['flat_run'] <= 1000000):
            raise ProjectError('PROJECT_HEALTH_FLAT_RUN')
        if 'max_rate' in rule:
            finite(rule['max_rate'], 0, 1e300)
    reference = document.get('reference')
    if reference is not None:
        sha(reference.get('sha256'))
        finite(reference.get('threshold', .25), 0, 100)
        for name, ref in reference.get('fields', {}).items():
            edges, counts = ref.get('edges'), ref.get('counts')
            if not isinstance(edges, list) or not 2 <= len(edges) <= 1024 or any(not number(v) for v in edges) or any(a >= b for a, b in zip(edges, edges[1:])) or not isinstance(counts, list) or len(counts) != len(edges) + 1 or any(type(n) is not int or n < 0 for n in counts) or sum(counts) < 30:
                raise ProjectError('PROJECT_REFERENCE_DISTRIBUTION_INVALID')


def quality(rows, fields, document, times=None):
    validate_health(document)
    if not isinstance(rows, list) or len(rows) > 1000000 or not fields or len(fields) > 512 or len(set(fields)) != len(fields):
        raise ProjectError('PROJECT_SAMPLE_LIMIT')
    if times is not None and len(times) != len(rows):
        raise ProjectError('PROJECT_TIME_LENGTH')
    result = []
    for col, name in enumerate(fields):
        rule = document['fields'].get(name, {})
        missing, low, high, flat, rate, longest = [], [], [], [], [], 0
        previous, run, values = None, 0, []
        for i, row in enumerate(rows):
            v = row.get(name) if isinstance(row, dict) else row[col] if isinstance(row, list) and col < len(row) else None
            if not number(v):
                missing.append(i)
                previous, run = None, 0
                continue
            values.append(v)
            if 'minimum' in rule and v < rule['minimum']:
                low.append(i)
            if 'maximum' in rule and v > rule['maximum']:
                high.append(i)
            run = run + 1 if previous is not None and previous == v else 1
            longest = max(longest, run)
            if rule.get('flat_run') and run == rule['flat_run']:
                flat.append(i - run + 1)
            if 'max_rate' in rule and previous is not None and times is not None and number(times[i]) and number(times[i - 1]) and times[i] > times[i - 1] and abs((v - previous) / (times[i] - times[i - 1])) > rule['max_rate']:
                rate.append(i)
            previous = v
        reference = document.get('reference', {}).get('fields', {}).get(name)
        drift = {'state': 'not_configured', 'psi': None}
        if reference:
            if len(values) < 30:
                drift = {'state': 'insufficient_samples', 'psi': None}
            else:
                import bisect
                bins = [0] * len(reference['counts'])
                for value in values:
                    bins[bisect.bisect_right(reference['edges'], value)] += 1
                a = [max(1e-6, c / sum(reference['counts'])) for c in reference['counts']]
                b = [max(1e-6, c / len(values)) for c in bins]
                psi = sum((y - x) * math.log(y / x) for x, y in zip(a, b))
                drift = {'state': 'shifted' if psi > document['reference'].get('threshold', .25) else 'within_reference', 'psi': psi, 'reference_sha256': document['reference']['sha256']}
        issues = {'missing': missing, 'below_range': low, 'above_range': high, 'flat_windows': flat, 'rate_exceeded': rate}
        result.append({'field': name, 'samples': len(rows), 'finite': len(values), 'issues': {k: {'count': len(v), 'first_rows': v[:100]} for k, v in issues.items()}, 'longest_constant': longest, 'drift': drift})
    return {'format': 'fluxscope.health-report.v1', 'fields': result, 'truth_evaluated': False}


def validate_transform(spec):
    if not isinstance(spec, dict) or spec.get('op') not in ('scale', 'difference', 'derivative', 'moving_mean', 'integral'):
        raise ProjectError('PROJECT_TRANSFORM_UNSUPPORTED')
    if spec['op'] == 'scale':
        finite(spec.get('factor', 1), -1e100, 1e100)
        finite(spec.get('offset', 0), -1e100, 1e100)
    if spec['op'] == 'moving_mean' and (type(spec.get('window')) is not int or not 1 <= spec['window'] <= 10000):
        raise ProjectError('PROJECT_TRANSFORM_WINDOW')


def derive(points, spec):
    """Input is explicit [{x,y,key}]. Missing/gaps reset state, never interpolate."""
    from collections import deque
    validate_transform(spec)
    output, queue, total, integral, previous = [], deque(), 0.0, 0.0, None
    for row in points:
        x, y, value = row.get('x'), row.get('y'), None
        if not number(x) or not number(y) or previous is not None and (x <= previous['x'] or row.get('gap')):
            queue.clear()
            total, integral, previous = 0.0, 0.0, None
        else:
            op = spec['op']
            if op == 'scale':
                value = y * spec.get('factor', 1) + spec.get('offset', 0)
            elif op in ('difference', 'derivative') and previous is not None:
                value = y - previous['y']
                if op == 'derivative':
                    value /= x - previous['x']
            elif op == 'moving_mean':
                queue.append(y)
                total += y
                if len(queue) > spec['window']:
                    total -= queue.popleft()
                if len(queue) == spec['window']:
                    value = total / len(queue)
            elif op == 'integral':
                if previous is not None:
                    integral += (y + previous['y']) / 2 * (x - previous['x'])
                value = integral
            previous = {'x': x, 'y': y}
        if value is not None and not number(value):
            raise ProjectError('PROJECT_TRANSFORM_OVERFLOW')
        output.append(dict(row, y=value))
    return {'format': 'fluxscope.derived.v1', 'transform': spec, 'source_sha256': digest(points), 'points': output}


def align(points, offset_seconds, uncertainty_seconds=None):
    finite(offset_seconds, -1e12, 1e12)
    if uncertainty_seconds is not None:
        finite(uncertainty_seconds, 0, 1e12)
    return {'format': 'fluxscope.alignment.v1', 'offset_seconds': offset_seconds, 'uncertainty_seconds': uncertainty_seconds,
            'points': [dict(p, aligned_time=p['sample_time'] + offset_seconds if number(p.get('sample_time')) else None) for p in points]}


REFERENCE_EXECUTION = ('mapping','targets','target_column','target_factor','input_kind','time_column','axis_column','sample_interval','warmup','max_points','group_selection','format')


def reference_context(record):
    manifest=record.get('manifest') or {}
    resources=manifest.get('resources',[])
    request=record.get('request') or {}
    declared=next((r.get('declaration') for r in resources if r.get('role')=='model'),None)
    if declared is None:
        from app.workflow import DECLARATION
        declared={k:v for k,v in request.get('model',{}).items() if k in DECLARATION}
    hashes={role:next((r.get('sha256') for r in resources if r.get('role')==role),None) for role in ('weight','dataset','scaler')}
    if any(not isinstance(hashes[k],str) or re.fullmatch('[a-f0-9]{64}',hashes[k]) is None for k in ('weight','dataset')) or request.get('input_kind')=='raw' and not hashes['scaler']:
        raise ProjectError('PROJECT_REFERENCE_CONTEXT_MISSING')
    return {'resources':hashes,'model_declaration':declared,'execution':{k:request[k] for k in REFERENCE_EXECUTION if k in request}}


def reference_template(record):
    context=reference_context(record)
    model=record['request']['model'];outputs=model.get('outputs') or [{'id':'prediction'}]
    points=[p for p in record.get('points',[]) if number(p.get('prediction')) or any(number(v.get('prediction')) for v in p.get('outputs',{}).values())]
    selected=points[::max(1,len(points)//16)][:16]
    return {'format':'fluxscope.reference.v1','domain':'stored_prediction','weight_sha256':context['resources']['weight'],'context':context,
            'tolerances':{o['id']:{'atol':0.00001,'rtol':0.00001} for o in outputs},
            'samples':[{'group':p.get('group',''),'sample_key':p.get('sample_key',p['row']),'outputs':{o['id']:None for o in outputs}} for p in selected]}


def reference_check(record, reference):
    if not isinstance(reference, dict) or reference.get('format') != 'fluxscope.reference.v1' or reference.get('domain') != 'stored_prediction':
        raise ProjectError('PROJECT_REFERENCE_INVALID')
    if record.get('request',{}).get('imported_result'):
        raise ProjectError('PROJECT_REFERENCE_EXECUTION_REQUIRED',409)
    if not same_json(reference.get('context'),reference_context(record)):
        raise ProjectError('PROJECT_REFERENCE_CONTEXT_CHANGED',409)
    sha(reference.get('weight_sha256'))
    actual = next((r.get('sha256') for r in (record.get('manifest') or {}).get('resources', []) if r.get('role') == 'weight'), None)
    if actual != reference['weight_sha256'] or record.get('status') != 'completed':
        raise ProjectError('PROJECT_REFERENCE_RUN_MISMATCH')
    expected = reference.get('samples')
    if not isinstance(expected, list) or not 1 <= len(expected) <= 10000 or not isinstance(reference.get('tolerances'), dict):
        raise ProjectError('PROJECT_REFERENCE_INVALID')
    index, duplicate = {}, set()
    for p in record.get('points', []):
        key = pack([str(p.get('group', '')), str(p.get('sample_key', p['row']))])
        if key in index:
            duplicate.add(key)
        index[key] = p
    primary = (record['request']['model'].get('outputs') or [{'id': 'prediction'}])[0]['id']
    checks, used = [], set()
    for sample in expected:
        key = pack([str(sample.get('group', '')), str(sample.get('sample_key'))])
        if key in duplicate or key in used:
            raise ProjectError('PROJECT_REFERENCE_SAMPLE_DUPLICATE')
        used.add(key)
        p = index.get(key)
        if not p or not isinstance(sample.get('outputs'), dict) or not sample['outputs']:
            raise ProjectError('PROJECT_REFERENCE_SAMPLE_MISSING')
        for output, target in sample['outputs'].items():
            tolerance = reference['tolerances'].get(output)
            if not tolerance or not number(target):
                raise ProjectError('PROJECT_REFERENCE_TOLERANCE')
            atol, rtol = finite(tolerance.get('atol'), 0, 1e100), finite(tolerance.get('rtol', 0), 0, 1e10)
            got = p.get('outputs', {}).get(output, p if output == primary else {}).get('prediction')
            checks.append({'group': sample.get('group', ''), 'sample_key': sample['sample_key'], 'output': output, 'expected': target, 'actual': got,
                           'passed': number(got) and abs(got - target) <= atol + rtol * abs(target)})
            if len(checks)>10000:
                raise ProjectError('PROJECT_REFERENCE_CHECK_LIMIT')
    return {'format': 'fluxscope.admission.v1', 'status': 'passed' if all(c['passed'] for c in checks) else 'failed',
            'weight_sha256': actual, 'model_declaration':reference_context(record)['model_declaration'], 'scaler_sha256':reference_context(record)['resources']['scaler'], 'reference_sha256': digest(reference), 'run_id': record['id'], 'checks': checks}


def coverage(expected, records, regression_fraction=.05):
    finite(regression_fraction, 0, 100)
    if not isinstance(expected, list) or len(expected) > 10000:
        raise ProjectError('PROJECT_COVERAGE_LIMIT')
    dimensions = ('model_id', 'weight_id', 'dataset_id', 'domain', 'temperature', 'condition', 'output_id', 'unit')
    cells = []
    for want in expected:
        matching = [r for r in records if all(str(r.get(k, '')) == str(want.get(k, '')) for k in dimensions)]
        good = [r for r in matching if r.get('status') == 'completed' and number(r.get('RMSE')) and r.get('scored', 0) > 0]
        last = matching[-1] if matching else None
        state = 'untested' if not matching else 'incompatible' if last.get('status') == 'incompatible' else 'failed' if last.get('status') in ('failed', 'interrupted', 'cancelled') else 'unscored'
        delta = None
        if last in good:
            state = 'completed'
            if len(good) > 1:
                delta = good[-1]['RMSE'] - good[0]['RMSE']
                if delta > abs(good[0]['RMSE']) * regression_fraction:
                    state = 'regressed'
        if len({r.get('comparison_identity') for r in good if r.get('comparison_identity')})>1:
            state,delta='incompatible',None
        cells.append({'identity': {k: want.get(k, '') for k in dimensions}, 'state': state, 'runs': len(matching), 'last_run': last.get('run_id') if last else None, 'RMSE': last.get('RMSE') if last in good and state!='incompatible' else None, 'delta_RMSE': delta})
    return {'format': 'fluxscope.coverage.v1', 'cells': cells, 'aggregated_metrics': None}


def labeled_candidates(record, annotations, include_draft=False):
    from app.record_identity import digest as content_digest
    source = content_digest(record)
    accepted = []
    for a in annotations:
        validate_document('label', a)
        if a['record_sha256'] != source:
            raise ProjectError('PROJECT_LABEL_SOURCE_CHANGED')
        if a['review'] != 'reviewed' and not (include_draft and a['review'] == 'draft'):
            continue
        selected = []
        for p in record['points']:
            value = p.get('row') if a['axis'] == 'row' else p.get(a['axis'])
            if str(p.get('group','')) == a.get('group','') and number(value) and a['start'] <= value <= a['end']:
                selected.append(p)
        accepted.append({'annotation': a, 'points': selected})
    return {'format': 'fluxscope.labeled-candidates.v1', 'source_format':'fluxscope.record-content.v1', 'source_sha256': source, 'candidates': accepted, 'training_started': False}
