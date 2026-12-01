"""EncoderComparison V1.0. Causal encoders; common projection, bottleneck and head."""
import math
from functools import partial
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.checkpoint import checkpoint

class CausalConv(nn.Module):
    def __init__(self, cin, cout, kernel=3, dilation=1):
        super().__init__()
        self.left = (kernel-1)*dilation
        self.conv = nn.Conv1d(cin, cout, kernel, dilation=dilation)
    def forward(self, x):
        return self.conv(F.pad(x, (self.left, 0)))

class ResidualBlock(nn.Module):
    def __init__(self, width, dilation):
        super().__init__()
        self.first = CausalConv(width, width, dilation=dilation)
        self.second = CausalConv(width, width, dilation=dilation)
    def forward(self, x):
        return F.silu(x + self.second(F.silu(self.first(x))))

class FullCausalTransformer(nn.Module):
    """Standard post-norm encoder, exact full attention in query blocks.

    Blocking changes allocation, not attention support. No local mask, downsampling,
    truncated gradients, linear attention or hidden window is introduced.
    """
    def __init__(self, width=128, heads=4, ff=256, block=64):
        super().__init__()
        self.layer = nn.TransformerEncoderLayer(width, heads, ff, dropout=0., batch_first=True)
        self.width, self.heads, self.block = width, heads, block
        self.position_scale=1.0
    def attention_block(self, q, k, v, start):
        query_rows = torch.arange(start, start+q.shape[-2], device=q.device)
        key_rows = torch.arange(k.shape[-2], device=q.device)
        logits = torch.matmul(q, k.transpose(-2, -1))/math.sqrt(q.shape[-1])
        logits = logits.masked_fill(key_rows[None, :] > query_rows[:, None], float('-inf'))
        return torch.matmul(torch.softmax(logits, dim=-1), v)
    def position(self, x):
        pos = torch.arange(x.shape[1], dtype=x.dtype, device=x.device)[:, None]
        freq = torch.exp(torch.arange(0, self.width, 2, device=x.device, dtype=x.dtype)*(-math.log(10000.)/self.width))
        pe = torch.zeros(x.shape[1], self.width, dtype=x.dtype, device=x.device)
        pe[:, 0::2], pe[:, 1::2] = torch.sin(pos*freq), torch.cos(pos*freq)
        return x + self.position_scale*pe[None]
    def forward(self, x):
        x = self.position(x)
        b, n, width = x.shape
        attn = self.layer.self_attn
        q, k, v = F.linear(x, attn.in_proj_weight, attn.in_proj_bias).chunk(3, dim=-1)
        q, k, v = [a.reshape(b, n, self.heads, width//self.heads).transpose(1, 2) for a in (q, k, v)]
        chunks = []
        for start in range(0, n, self.block):
            end = min(start+self.block, n)
            fn = partial(self.attention_block, start=start)
            args = (q[:, :, start:end], k[:, :, :end], v[:, :, :end])
            z = checkpoint(fn, *args) if self.training and torch.is_grad_enabled() else fn(*args)
            chunks.append(z)
        z = torch.cat(chunks, dim=-2).transpose(1, 2).reshape(b, n, width)
        z = self.layer.norm1(x + self.layer.dropout1(attn.out_proj(z)))
        ff = self.layer.linear2(self.layer.dropout(self.layer.activation(self.layer.linear1(z))))
        return self.layer.norm2(z + self.layer.dropout2(ff))

class PrefixEndpointBiLSTM(nn.Module):
    """Exact BiLSTM(prefix) output at prefix[-1], computed for all prefixes.

    The forward direction retains the prefix. At its endpoint the backward
    direction has only one input and zero initial state. This is NOT h_n's
    reverse summary of the whole prefix, nor offline full-sequence prediction.
    """
    def __init__(self):
        super().__init__()
        self.forward_rnn=nn.LSTM(32,128,num_layers=1,batch_first=True)
        self.backward_rnn=nn.LSTM(32,128,num_layers=1,batch_first=True)
    def forward(self,x,state=None):
        forward,state=self.forward_rnn(x,state)
        zeros=x.new_zeros(x.shape[0],x.shape[1],128)
        r=self.backward_rnn
        gates=F.linear(x,r.weight_ih_l0,r.bias_ih_l0)+F.linear(zeros,r.weight_hh_l0,r.bias_hh_l0)
        i,f,g,o=gates.chunk(4,dim=-1)
        cell=torch.sigmoid(f)*zeros+torch.sigmoid(i)*torch.tanh(g)
        backward=torch.sigmoid(o)*torch.tanh(cell)
        return torch.cat([forward,backward],dim=-1),state

class Network(nn.Module):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.proj = nn.Sequential(nn.Linear(3, 32), nn.SiLU())
        if name in ('GRU', 'LSTM'):
            self.rnn = (nn.GRU if name == 'GRU' else nn.LSTM)(32, 128, num_layers=1, batch_first=True)
        elif name == 'BiLSTM':
            self.rnn=PrefixEndpointBiLSTM()
        elif name == 'CNN':
            self.encoder = nn.Sequential(CausalConv(32, 128), nn.SiLU(), CausalConv(128, 128), nn.SiLU(), CausalConv(128, 128), nn.SiLU())
        elif name == 'TCN':
            self.encoder = nn.Sequential(nn.Conv1d(32, 128, 1), *[ResidualBlock(128, d) for d in (1, 2, 4, 8)])
        elif name == 'Transformer':
            self.encoder = nn.Sequential(nn.Linear(32, 128), FullCausalTransformer())
        else:
            raise ValueError(name)
        self.norm = nn.Sequential(nn.Linear(256 if name=='BiLSTM' else 128, 8), nn.Tanh())
        self.head = nn.Sequential(nn.Linear(8, 64), nn.SiLU(), nn.Dropout(.1), nn.Linear(64, 1))
    def encode(self, x, state=None):
        x = self.proj(x)
        if self.name in ('GRU', 'LSTM', 'BiLSTM'):
            x, state = self.rnn(x, state)
        elif self.name in ('CNN', 'TCN'):
            x, state = self.encoder(x.transpose(1, 2)).transpose(1, 2), None
        else:
            x, state = self.encoder(x), None
        return self.norm(x), state
    def forward(self, x, state=None):
        x, state = self.encode(x, state)
        return self.head(x).squeeze(-1), state

@torch.no_grad()
def predict(net, x, chunk=1024):
    net.eval()
    if net.name in ('GRU', 'LSTM', 'BiLSTM'):
        state, pieces = None, []
        for start in range(0, len(x), chunk):
            value, state = net(x[None, start:start+chunk], state)
            pieces.append(value[0].cpu())
        return torch.cat(pieces).numpy()
    return net(x[None])[0][0].cpu().numpy()
