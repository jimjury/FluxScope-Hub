"""Registered row-wise SOHUDA network and saved affine preprocessing.

Architecture matches the supplied fixed CNN; no training, fitting or label access.
"""
import numpy as np
import torch
from torch import nn

FEATURES = ['Avg_Capacity', 'Max_Capacity', 'v_low', 'v_high']


class ResidualCNNBlock(nn.Module):
    def __init__(self, channels, dropout):
        super().__init__()
        self.net = nn.Sequential(nn.Conv1d(channels, channels, 3, padding=1),
                                 nn.BatchNorm1d(channels), nn.SiLU(), nn.Dropout(dropout),
                                 nn.Conv1d(channels, channels, 1), nn.BatchNorm1d(channels))
        self.act = nn.SiLU()

    def forward(self, value):
        return self.act(value + self.net(value))


class SOHUDA(nn.Module):
    def __init__(self, width, depth, dropout=0.):
        super().__init__()
        if type(width) is not int or not 2 <= width <= 256 or type(depth) is not int or not 1 <= depth <= 4:
            raise ValueError('Unsupported registered SOHUDA dimensions')
        self.token_proj = nn.Linear(1, width)
        self.feature = nn.Sequential(*[ResidualCNNBlock(width, dropout) for _ in range(depth)])
        self.regressor = nn.Sequential(nn.Linear(width, width // 2), nn.SiLU(), nn.Dropout(dropout), nn.Linear(width // 2, 1))

    def forward(self, value):
        value = self.token_proj(value.unsqueeze(-1)).transpose(1, 2)
        feature = self.feature(value).mean(-1)
        return self.regressor(feature), feature


def decode(value):
    if isinstance(value, list):
        return [decode(v) for v in value]
    if not isinstance(value, dict) or '_type' not in value:
        return value
    kind = value['_type']
    if kind == 'ndarray':
        return np.asarray(value['value'], dtype=value['dtype'])
    if kind == 'tuple':
        return tuple(decode(v) for v in value['items'])
    if kind == 'dict':
        return {decode(k): decode(v) for k, v in value['items']}
    if kind in ('MinMaxScaler', 'SegmentDomainScaler'):
        return decode(value['state'])
    raise ValueError('Unsupported portable scaler type')


def affine(state):
    scale = np.asarray(state['scale_'], dtype=np.float32)
    offset = np.asarray(state['min_'], dtype=np.float32)
    if scale.shape != (2,) or offset.shape != (2,) or not np.isfinite(scale).all() or not np.isfinite(offset).all():
        raise ValueError('Invalid saved affine state')
    return {'scale': scale.tolist(), 'offset': offset.tolist()}


def transform_spec(checkpoint):
    if checkpoint.get('input_transform'):
        return checkpoint['input_transform']
    if 'target_scaler_portable' not in checkpoint:
        raise ValueError('Original saved target scaler is required; never fit one')
    state = decode(checkpoint['target_scaler_portable'])
    intervals, seen = [], set()
    for key, value in state['capacity_scalers'].items():
        canonical = tuple(float(np.float32(v)) for v in key)
        if canonical in seen:
            raise ValueError('Voltage interval keys collide at model float32 precision')
        seen.add(canonical)
        intervals.append({'voltage': list(canonical), **affine(value)})
    return {'kind': 'segment_minmax_v1', 'capacity': intervals,
            'fallback': affine(state['global_capacity_scaler']), 'voltage': affine(state['voltage_scaler'])}


class Predictor:
    def __init__(self, checkpoint, device, features):
        if list(features) != FEATURES or checkpoint.get('feature_columns', FEATURES) != FEATURES:
            raise ValueError('SOHUDA needs the declared four features in original order')
        cfg = checkpoint['config']
        self.net = SOHUDA(cfg['width'], cfg['depth'], cfg.get('dropout', 0.)).to(device).eval()
        self.net.load_state_dict(checkpoint.get('model_state_dict', checkpoint.get('model')), strict=True)
        self.device = device
        spec = transform_spec(checkpoint)
        if spec.get('kind') != 'segment_minmax_v1':
            raise ValueError('Unsupported preprocessing declaration')
        self.voltage, self.fallback = spec['voltage'], spec['fallback']
        self.capacity = {tuple(float(np.float32(x)) for x in item['voltage']): item for item in spec['capacity']}

    def transform(self, vector):
        raw = np.asarray(vector, dtype=np.float32)
        if raw.shape != (4,) or not np.isfinite(raw).all():
            raise ValueError('SOHUDA input must contain four finite features')
        x = raw.copy()
        cap = self.capacity.get(tuple(float(v) for v in raw[2:]), self.fallback)
        for part, rule in ((slice(0, 2), cap), (slice(2, 4), self.voltage)):
            x[part] *= np.asarray(rule['scale'], dtype=np.float32)
            x[part] += np.asarray(rule['offset'], dtype=np.float32)
        if not np.isfinite(x).all():
            raise ValueError('Saved preprocessing produced a nonfinite input')
        return x

    def predict_one(self, vector):
        with torch.no_grad():
            value = torch.as_tensor(self.transform(vector), device=self.device).reshape(1, 4)
            return float(self.net(value)[0].reshape(-1)[0].item())
