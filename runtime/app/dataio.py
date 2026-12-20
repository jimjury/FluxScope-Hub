"""Strict, explicit data import. No imputation, label guessing or scaler fitting."""
from datetime import date, datetime
import re
import json
from pathlib import Path


def load_table(path, options=None):
    import pandas as pd
    import numpy as np
    options = options or {}
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in ['.csv', '.tsv', '.txt']:
        delimiter = options.get('delimiter') or ('\t' if suffix == '.tsv' else None)
        encoding = options.get('encoding') or 'utf-8-sig'
        try:
            frame = pd.read_csv(path, sep=delimiter, engine='python', encoding=encoding)
        except UnicodeDecodeError:
            if options.get('encoding'):
                raise
            frame = pd.read_csv(path, sep=delimiter, engine='python', encoding='gb18030')
        if not isinstance(frame.index, pd.RangeIndex):
            raise ValueError('数据列数与表头不一致。请检查多余字段或错误的分隔符。')
    elif suffix in ['.xlsx', '.xls', '.xlsm']:
        sheet = options.get('sheet') or 0
        frame = pd.read_excel(path, sheet_name=sheet)
    elif suffix in ['.json', '.jsonl', '.ndjson']:
        source = path.read_text(encoding='utf-8-sig')
        if suffix == '.json':
            value = json.loads(source)
            if isinstance(value, dict) and isinstance(value.get('data'), list):
                value = value['data']
        else:
            value = [json.loads(line) for line in source.split('\n') if line.strip()]
        if isinstance(value, list):
            for i, row in enumerate(value, 1):
                if not isinstance(row, dict):
                    raise ValueError(f'第{i}条数据不是有效的数据记录。')
        elif not isinstance(value, dict) or any(not isinstance(v, list) for v in value.values()) or len({len(v) for v in value.values()}) > 1:
            raise ValueError('JSON列必须是等长数组。')
        # Preserve raw JSON boolean/null types for selected-column validation.
        frame = pd.DataFrame(value, dtype=object)
    elif suffix == '.parquet':
        frame = pd.read_parquet(path)
    elif suffix == '.feather':
        frame = pd.read_feather(path)
    elif suffix in ['.npz', '.npy', '.mat']:
        names = [x.strip() for x in options.get('array_columns', '').split(',') if x.strip()]
        if suffix == '.mat':
            from scipy.io import loadmat
            arrays = {k: v for k, v in loadmat(path).items() if not k.startswith('__')}
        elif suffix == '.npz':
            with np.load(path, allow_pickle=False) as z:
                arrays = {k: z[k] for k in z.files}
        else:
            arrays = {'data': np.load(path, allow_pickle=False)}
        if arrays and all(v.ndim == 1 for v in arrays.values()) and len({len(v) for v in arrays.values()}) == 1:
            frame = pd.DataFrame(arrays)
        else:
            key = options.get('array_key') or ('data' if 'data' in arrays else next(iter(arrays)))
            array = arrays[key]
            if array.dtype.names:
                frame = pd.DataFrame.from_records(array)
            else:
                if array.ndim != 2:
                    raise ValueError('Array must be a two-dimensional matrix or named one-dimensional columns')
                frame = pd.DataFrame(array, columns=names or ['column_' + str(i) for i in range(array.shape[1])])
    else:
        raise ValueError('Unsupported data format: ' + suffix)
    frame.columns = [str(c).strip() for c in frame.columns]
    if len(set(frame.columns)) != len(frame.columns):
        raise ValueError('Duplicate column names are not allowed')
    if not len(frame) or not len(frame.columns):
        raise ValueError('Data table is empty')
    return frame


_DECIMAL = re.compile(r'[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?')


def _numeric(series):
    import numpy as np
    import pandas as pd
    from pandas.api.types import is_bool_dtype, is_float_dtype, is_integer_dtype
    if is_bool_dtype(series.dtype):
        return np.full(len(series), np.nan)
    if is_float_dtype(series.dtype) or is_integer_dtype(series.dtype):
        return series.to_numpy(dtype=np.float64, na_value=np.nan)
    allowed = series.map(lambda v: (isinstance(v, str) and _DECIMAL.fullmatch(v.strip()) is not None)
                         or (isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, (bool, np.bool_))))
    return pd.to_numeric(series.where(allowed), errors='coerce').to_numpy(dtype=np.float64, na_value=np.nan)


def _check_finite(values, column, role, hint):
    import numpy as np
    invalid = np.flatnonzero(~np.isfinite(values))
    if len(invalid):
        raise ValueError(f'第{invalid[0]+1}条数据，{role}列「{column}」缺失或不是有效数值。{hint}')


def _times(series, column):
    import numpy as np
    import pandas as pd
    values = _numeric(series)
    # Only fall back for a datetime column, not a numeric column with missing values.
    if not np.isfinite(values).any() and series.map(
        lambda v: isinstance(v, (str, date, datetime, np.datetime64)) or pd.api.types.is_scalar(v) and pd.isna(v)
    ).all():
        # Never reinterpret numeric-looking strings or blanks as dates.
        raw_dates = series.map(lambda v: None if isinstance(v, str) and
                               (not v.strip() or _DECIMAL.fullmatch(v.strip())) else v)
        parsed = pd.to_datetime(raw_dates, errors='coerce', utc=True)
        first_valid = parsed.first_valid_index()
        if first_valid is not None:
            values = (parsed - parsed.loc[first_valid]).dt.total_seconds().to_numpy()
    _check_finite(values, column, '时间', '请修正数值秒或日期时间；仅在数据等间隔时可改用采样间隔。')
    bad = np.flatnonzero(np.diff(values) < 0)
    if len(bad):
        raise ValueError(f'第{bad[0]+2}条数据，时间列「{column}」小于上一条，必须非递减。')
    return values


def chart_preview(path, options=None):
    """Numerical file values only, before model mapping/scaling; keep source row positions."""
    import numpy as np

    frame = load_table(path, options)
    # Bound the response rather than the file. All columns remain discoverable.
    limit = min(len(frame), 2000, max(1, 120_000 // len(frame.columns)))
    columns, values = [], []
    for col in frame.columns:
        series = _numeric(frame[col])
        if not np.isfinite(series).any():
            continue
        columns.append(col)
        values.append([float(v) if np.isfinite(v) else None for v in series[:limit]])
    return {'rows': len(frame), 'shown': limit, 'columns': columns, 'values': values}


def preview(path, options=None):
    import numpy as np
    f = load_table(path, options)
    numeric = {}
    for c in f.columns:
        s = _numeric(f[c])
        finite = s[np.isfinite(s)]
        numeric[c] = {'numeric_rows': len(finite), 'missing_rows': len(s) - len(finite),
                      'min': float(finite.min()) if len(finite) else None,
                      'max': float(finite.max()) if len(finite) else None}
    return {'rows': len(f), 'columns': list(f.columns), 'sample': json.loads(f.head(6).to_json(orient='records', date_format='iso')),
            'numeric': numeric}


def quality(path, fmt=None, *, required=(), mapping=None, time_column='', group_selection=None):
    import numpy as np
    frame=load_table(path,fmt);columns={};issues=0
    if group_selection is not None:
        from app.experiments import read,select
        indexes,_=select(read(path),group_selection);frame=frame.iloc[indexes].reset_index(drop=True)
    for feature in required:
        name=(mapping or {}).get(feature,feature)
        values=_numeric(frame[name]) if name in frame else np.full(len(frame),np.nan)
        finite=np.asarray(values)[np.isfinite(values)];invalid=len(frame)-len(finite)
        columns[name]={'numeric':len(finite),'invalid':invalid,'min':float(finite.min()) if len(finite) else None,'max':float(finite.max()) if len(finite) else None}
        if invalid:issues+=1
    disorder=0
    if time_column:
        if time_column not in frame:issues+=1
        else:
            values=np.asarray(_numeric(frame[time_column]));disorder=int(np.sum(np.diff(values[np.isfinite(values)])<0))
            if disorder or not np.isfinite(values).all():issues+=1
    return {'rows':len(frame),'columns':columns,'issues':issues,'time_disorder':disorder}


def prepare(request, model, *, with_chart_axis=False, with_experiment=False):
    import pandas as pd
    import numpy as np
    from app.storage import local, read_json
    f = load_table(local(request['data_path']), request.get('format'))
    experiment=None
    if model.get('task_profile',{}).get('id')=='soh':
        from app.experiments import read,select
        context=read(local(request['data_path']))
        if context['features']!=model['features']:
            raise ValueError('Experiment feature order differs from the selected model')
        indexes,experiment=select(context,request.get('group_selection'))
        if request.get('mapping') or request.get('time_column') or request.get('scaler_path') or request.get('warmup',0)!=0 or request.get('input_kind')!='normalized' or request.get('max_points') is not None and request['max_points']<len(indexes):
            raise ValueError('Keep original experiment inputs, saved preprocessing and full selected test sets')
        f=f.iloc[indexes].reset_index(drop=True)
    from app.contract import input_columns, output_specs, target_bindings
    feature_names = model['features']
    columns = input_columns(model, request.get('mapping', {}))
    absent = [x for x in columns if x not in f.columns]
    if absent:
        raise ValueError('Missing feature columns: ' + ', '.join(absent))
    if len(columns) != len(set(columns)):
        raise ValueError('Each model feature needs its own input column')
    physical = np.column_stack([_numeric(f[col]) for col in columns])
    for j, col in enumerate(columns):
        _check_finite(physical[:, j], col, '输入', '请修正原数据；不会自动填值或删行。')
    x = physical.copy()
    scaler_path = request.get('scaler_path')
    if request.get('input_kind', 'raw') == 'raw' and scaler_path:
        scaler = read_json(local(scaler_path))
        for j, feature in enumerate(feature_names):
            offset = float(scaler['offset'][feature])
            scale = float(scaler['scale'][feature])
            if not np.isfinite(offset) or not np.isfinite(scale) or scale == 0:
                raise ValueError('Invalid scaler for ' + feature)
            x[:, j] = (x[:, j] - offset) / scale
    specs = output_specs(model)
    bindings = target_bindings(request, specs)
    labels = {}
    for key, (column, multiplier) in bindings.items():
        if column not in f.columns:
            raise ValueError('找不到真值列「' + column + '」')
        if 'targets' in request and (column in columns or column == request.get('time_column')):
            raise ValueError('真值列不得与输入或时间列重复：「' + column + '」')
        with np.errstate(over='ignore', invalid='ignore'):
            y = _numeric(f[column]) * multiplier
        _check_finite(y, column, '真值', '请修正真值，或选择「不提供真实值」只看预测。')
        labels[key] = y
    time_col = request.get('time_column')
    if time_col:
        if time_col not in f.columns:
            raise ValueError('Time column does not exist: ' + time_col)
        times = _times(f[time_col], time_col)
    else:
        interval = float(request.get('sample_interval', 1))
        if not np.isfinite(interval) or interval <= 0:
            raise ValueError('Sample interval must be positive')
        with np.errstate(over='ignore'):
            times = np.arange(len(f), dtype=np.float64) * interval
        _check_finite(times, '合成时间', '时间', '请检查采样间隔。')
    axis_col = request.get('axis_column')
    axis = None
    if axis_col:
        if axis_col not in f.columns:
            raise ValueError('找不到横轴列「' + axis_col + '」')
        axis = _numeric(f[axis_col])
        _check_finite(axis, axis_col, '横轴', '请选择完整的数值坐标列，或留空使用样本序号。')
        bad = np.flatnonzero(axis[1:] < axis[:-1])
        if len(bad):
            raise ValueError(f'第{bad[0]+2}条数据，横轴列「{axis_col}」小于上一条。请使用非递减坐标，或改用样本序号；不会重排数据。')
    # Always replay from row zero so historical state is not silently discarded.
    limit = int(request.get('max_points') or len(f))
    if limit <= 0:
        raise ValueError('max_points must be positive or blank for full data')
    with np.errstate(over='ignore', invalid='ignore'):
        x = x.astype(np.float32)
    for j, col in enumerate(columns):
        _check_finite(x[:, j], col, '模型输入', '数值超出模型范围，请检查数据和归一化参数。')
    n = min(limit, len(f))
    if 'outputs' in model or 'targets' in request:
        truth = {key: y[:n] for key, y in labels.items()}
    else:
        truth = next((y[:n] for y in labels.values()), None)
    result = (x[:n], physical[:n], truth, times[:n], len(f))
    result=(*result,None if axis is None else axis[:n]) if with_chart_axis else result
    return (*result,None if experiment is None else experiment[:n]) if with_experiment else result
