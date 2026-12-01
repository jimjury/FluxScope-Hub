"""Copy this adapter for another model; all paths in context are absolute.

Factory signature: create(context) -> object with predict_one(float32_vector).
The worker handles column mapping, scaling, timing, metrics and output records.
Your adapter must load existing weights, keep causal state and return one scalar.
"""


def create(context):
    import torch
    from models.network import Network

    class Predictor:
        def __init__(self):
            self.net = Network(input_dim=len(context['features']))
            # Only load checkpoints you trust. Arbitrary Python adapters execute code.
            try:
                ck = torch.load(context['weight'], map_location='cpu', weights_only=False)
            except TypeError:
                ck = torch.load(context['weight'], map_location='cpu')
            self.net.load_state_dict(ck.get('model', ck), strict=True)
            self.net.to(context['device']).eval()
            self.state = None

        def predict_one(self, vector):
            with torch.no_grad():
                x = torch.as_tensor(vector, device=context['device']).reshape(1, 1, -1)
                y, self.state = self.net(x, self.state)
                return float(y.reshape(-1)[-1].item())

    return Predictor()
