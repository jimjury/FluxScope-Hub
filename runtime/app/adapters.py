"""Adapters consume only observations already delivered to predict_one."""
import importlib.util
import inspect
from pathlib import Path


def torch_load(path):
    import torch
    if str(path).lower().endswith('.flux.json'):
        import json, base64
        import numpy as np
        value = json.loads(Path(path).read_text(encoding='utf-8'))
        if value.get('format') not in ('fluxscope.gru.fp32.v1', 'fluxscope.sohuda.fp32.v1'):
            raise ValueError('Unsupported FluxScope browser weight format')
        return {**{k: value[k] for k in ('config', 'input_transform', 'feature_columns') if k in value},
                'model': {k: torch.from_numpy(np.frombuffer(base64.b64decode(v['data']), dtype='<f4').copy().reshape(v['shape']))
                          for k, v in value['tensors'].items()}}
    # Existing local checkpoints include NumPy/config objects. Trusted model files only.
    try:
        return torch.load(str(path), map_location='cpu', weights_only=False)
    except TypeError:
        return torch.load(str(path), map_location='cpu')


def state_dict(ck):
    import torch
    if not isinstance(ck, dict):
        raise ValueError('Expected a checkpoint dictionary; use TorchScript adapter for exported modules')
    for key in ['model', 'state_dict', 'model_state_dict']:
        if isinstance(ck.get(key), dict):
            return {k.removeprefix('module.') if hasattr(k, 'removeprefix') else (k[7:] if k.startswith('module.') else k): v for k, v in ck[key].items()}
    if ck and all(isinstance(v, torch.Tensor) for v in ck.values()):
        return ck
    raise ValueError('Checkpoint must contain model/state_dict/model_state_dict or be a raw state_dict')


class TorchPredictor:
    def __init__(self, net, device, recurrent=True, script=False, width=None):
        import torch
        self.torch = torch
        self.net = net.to(device).eval()
        self.device, self.recurrent, self.script = device, recurrent, script
        self.width = width
        self.state = None
        self.history = []

    def predict_one(self, vector):
        torch = self.torch
        with torch.no_grad():
            x = torch.as_tensor(vector, device=self.device).reshape(1, 1, -1)
            if self.recurrent:
                y, self.state = self.net(x, self.state)
            else:
                self.history.append(x)
                value = self.net(torch.cat(self.history, dim=1))
                if self.width is not None and isinstance(value, (tuple, list, dict)):
                    raise ValueError('结构化模型输出请使用 Python 适配器。')
                y = value[0] if isinstance(value, (tuple, list)) else value
            if self.width is None:
                return float(y.reshape(-1)[-1].item())
            if y.ndim == 0 and self.width == 1:
                return float(y.item())
            if y.ndim == 0 or y.shape[-1] != self.width or y.ndim > 3 or (y.ndim >= 2 and y.shape[0] != 1):
                raise ValueError('模型输出最后一维必须等于已声明的目标数（批大小为 1）。')
            return y.reshape(-1, self.width)[-1].detach().cpu().numpy()


def create(model, weight_path, device='cpu'):
    from app.storage import ROOT, local
    from app.contract import output_specs
    specs = output_specs(model)
    width = len(specs) if 'outputs' in model else None
    adapter = model.get('adapter', 'builtin')
    if adapter == 'python':
        module_path = local(model['plugin_path'])
        spec = importlib.util.spec_from_file_location('fluxscope_user_adapter', str(module_path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        predictor = mod.create({'weight': str(weight_path), 'device': device,
                                'features': model['features'], 'outputs': specs, 'options': model.get('options', {}),
                                'root': str(ROOT)})
        if not callable(getattr(predictor, 'predict_one', None)):
            raise ValueError('Python adapter must return an object with predict_one(vector)')
        return predictor
    if adapter == 'onnx':
        import onnxruntime as ort
        import numpy as np
        providers = ['CPUExecutionProvider'] if device == 'cpu' else ['CUDAExecutionProvider', 'CPUExecutionProvider']
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, min(16, int(model.get('options', {}).get('threads', 1))))
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(weight_path), sess_options=options, providers=providers)
        if device == 'cuda' and 'CUDAExecutionProvider' not in session.get_providers():
            raise ValueError('CUDAExecutionProvider is unavailable; select CPU or install compatible onnxruntime-gpu')
        if len(session.get_inputs()) != 1:
            raise ValueError('Multi-input/state ONNX graphs need a Python adapter')
        input_shape = session.get_inputs()[0].shape
        if input_shape and isinstance(input_shape[-1], int) and input_shape[-1] != len(model['features']):
            raise ValueError('模型输入维度与特征声明不符。')
        if width is not None and len(session.get_outputs()) != 1:
            raise ValueError('多张量 ONNX 输出请使用 Python 适配器。')
        class OnnxPredictor:
            def __init__(self):
                self.history = []
            def predict_one(self, vector):
                self.history.append(vector.copy())
                x = np.asarray(self.history, dtype=np.float32)[None]
                outputs = session.run(None, {session.get_inputs()[0].name: x})
                y = np.asarray(outputs[0])
                if width is None:
                    return float(y.reshape(-1)[-1])
                if y.ndim == 0 and width == 1:
                    return float(y.item())
                if y.ndim == 0 or y.shape[-1] != width or y.ndim > 3 or (y.ndim >= 2 and y.shape[0] != 1):
                    raise ValueError('ONNX 输出最后一维必须等于已声明的目标数（批大小为 1）。')
                return y.reshape(-1, width)[-1]
        return OnnxPredictor()
    import torch
    if adapter == 'torchscript':
        # File objects avoid legacy Windows TorchScript Unicode-path failures.
        with Path(weight_path).open('rb') as stream:
            net = torch.jit.load(stream, map_location=device)
        return TorchPredictor(net, device, recurrent=False, script=True, width=width)
    if adapter != 'builtin':
        raise ValueError('Unknown adapter: ' + adapter)
    ck = torch_load(weight_path)
    if model.get('architecture') == 'SOHUDA':
        if len(specs) != 1:
            raise ValueError('SOHUDA has one declared output')
        from models.sohuda import Predictor
        return Predictor(ck, device, model['features'])
    weights = state_dict(ck)
    arch = model.get('architecture', 'GRU')
    if arch in ['GRU', 'LSTM']:
        from models.network import Network
        input_dim = weights['proj.0.weight'].shape[1]
        if input_dim != len(model['features']):
            raise ValueError('模型输入维度与权重或特征声明不符。')
        gate_count = 3 if arch == 'GRU' else 4
        hidden = weights['rnn.weight_hh_l0'].shape[0] // gate_count
        out_dim = weights['head.3.weight'].shape[0]
        if out_dim != (width or 1):
            raise ValueError('权重输出维度与模型声明不符。')
        net = Network(input_dim, hidden, weights['norm.0.weight'].shape[0], arch, out_dim,
                      weights['proj.0.weight'].shape[0], weights['head.0.weight'].shape[0])
    else:
        from models.encoder_models import Network
        if width is not None and width != 1:
            raise ValueError('此旧版内置架构只有一个输出；通用模型请使用 TorchScript、ONNX 或 Python 适配器。')
        if len(model['features']) != 3:
            raise ValueError('此旧版内置架构需要 3 个输入；通用模型请使用适配器。')
        net = Network(arch)
    net.load_state_dict(weights, strict=True)
    if arch == 'Transformer':
        net.encoder[1].position_scale = ck.get('config', {}).get('model_runtime', {}).get('position_scale', 1.)
    return TorchPredictor(net, device, recurrent=arch in ['GRU', 'LSTM', 'BiLSTM'], width=width if arch in ['GRU', 'LSTM'] and width != 1 else None)
