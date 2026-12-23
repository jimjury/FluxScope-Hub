"""Small synthetic GRU with independent expected outputs; no research assets."""
import base64
import json
import math
import struct


def model_and_csv(name='Acceptance synthetic GRU', rows=128):
    features = ['pressure_kPa', 'flow_Lmin', 'rpm', 'humidity_pct']
    shapes = {'proj.0.weight': [2, 4], 'proj.0.bias': [2], 'rnn.weight_ih_l0': [6, 2],
              'rnn.weight_hh_l0': [6, 2], 'rnn.bias_ih_l0': [6], 'rnn.bias_hh_l0': [6],
              'norm.0.weight': [2, 2], 'norm.0.bias': [2], 'head.0.weight': [2, 2],
              'head.0.bias': [2], 'head.3.weight': [2, 2], 'head.3.bias': [2]}
    tensors = {}
    for key, shape in shapes.items():
        values = [2.5, -4] if key == 'head.3.bias' else [0] * math.prod(shape)
        tensors[key] = {'shape': shape, 'data': base64.b64encode(
            struct.pack('<' + 'f' * len(values), *values)).decode()}
    model = {'format': 'fluxscope.gru.fp32.v1', 'name': name, 'architecture': 'GRU',
             'features': features, 'warmup': 0, 'outputs': [
                 {'id': 'pressure_hat', 'label': '预测压力', 'unit': 'kPa', 'factor': 1},
                 {'id': 'vibration', 'label': '振动强度', 'unit': 'mm/s', 'factor': 1}],
             'tensors': tensors}
    csv = 'time,' + ','.join(features) + ',truth_pressure\n'
    csv += '\n'.join(','.join(map(str, [i, 10+i/10, math.sin(i/5), 500+i, 40+i % 5,
                                       2 if i % 2 == 0 else 4])) for i in range(rows)) + '\n'
    return json.dumps(model, ensure_ascii=False).encode(), csv.encode()
