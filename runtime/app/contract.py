"""The model declares output semantics. Data only binds named inputs and optional truth."""
import math
import re


def factor(value, name):
    if isinstance(value, bool):
        raise ValueError(name + '必须是有限非零数值。')
    try:
        n = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError(name + '必须是有限非零数值。') from None
    if not math.isfinite(n) or not n:
        raise ValueError(name + '必须是有限非零数值。')
    return n


def output_specs(model):
    if 'outputs' not in model:
        return [{'id': 'prediction', 'label': model.get('output_name') or '预测值',
                 'unit': model.get('output_unit', '%'), 'factor': factor(model.get('output_factor', 100), '输出倍率')}]
    rows = model['outputs']
    if not isinstance(rows, list) or not rows:
        raise ValueError('模型必须声明至少一个输出。')
    outputs, seen = [], set()
    for item in rows:
        key = item.get('id') if isinstance(item, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}', key) or key in seen:
            raise ValueError('输出 ID 必须唯一，使用字母、数字、下划线、点或短横线。')
        label, unit = item.get('label', key), item.get('unit', '')
        if not isinstance(label, str) or not label.strip() or not isinstance(unit, str):
            raise ValueError('输出名称和单位必须是文本。')
        outputs.append({'id': key, 'label': label.strip(), 'unit': unit.strip(),
                        'factor': factor(item.get('factor', 1), key + ' 输出倍率')})
        seen.add(key)
    return outputs


def target_bindings(request, specs):
    ids = [s['id'] for s in specs]
    if 'targets' not in request:
        if len(ids) != 1 and request.get('target_column'):
            raise ValueError('多输出模型必须分别设置真值列。')
        raw = {ids[0]: {'column': request['target_column'], 'factor': request.get('target_factor', 100)}} if request.get('target_column') else {}
    else:
        raw = request['targets']
    if not isinstance(raw, dict) or set(raw) - set(ids):
        raise ValueError('真值绑定必须对应模型声明的输出。')
    bindings = {}
    used = set()
    for key, rule in raw.items():
        if not isinstance(rule, dict) or not isinstance(rule.get('column'), str) or not rule['column']:
            raise ValueError('真值列无效：' + key)
        col = rule['column']
        if col in used:
            raise ValueError('不同输出不可重复绑定同一真值列：' + col)
        used.add(col)
        bindings[key] = (col, factor(rule.get('factor', 1), key + ' 真值倍率'))
    return bindings


def input_columns(model, mapping):
    features = model.get('features')
    if not isinstance(features, list) or not features or any(not isinstance(f, str) or not f.strip() for f in features) or len(set(features)) != len(features):
        raise ValueError('模型必须声明按顺序排列、互不重复的输入特征。')
    if not isinstance(mapping, dict) or set(mapping) - set(features):
        raise ValueError('输入映射含有模型未声明的特征。')
    cols = [mapping.get(f, f) for f in features]
    if any(not isinstance(c, str) or not c.strip() for c in cols) or len(cols) != len(set(cols)):
        raise ValueError('每个模型特征必须对应一列不同的数据。')
    return cols


def output_values(value, specs):
    import numpy as np
    ids = [s['id'] for s in specs]
    if isinstance(value, dict):
        if set(value) != set(ids):
            raise ValueError('模型返回的输出键与声明不一致。')
        value = [value[k] for k in ids]
    vals = np.asarray(value)
    if vals.ndim > 1 or vals.size != len(ids) or vals.dtype.kind not in 'fiu':
        raise ValueError(f'模型返回的数值不可用，声明输出数为 {len(ids)}，实际返回形状为 {vals.shape}。')
    return vals.reshape(-1).astype(np.float64)
