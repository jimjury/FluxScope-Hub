"""State-dict compatible backbone of the supplied SOC experiments."""
import torch
from torch import nn


class Network(nn.Module):
    def __init__(self, input_dim=3, hidden=128, bottleneck=8, cell='GRU', output_dim=1, projection=32, head_dim=64):
        super().__init__()
        self.proj = nn.Sequential(nn.Linear(input_dim, projection), nn.SiLU())
        self.rnn = (nn.GRU if cell == 'GRU' else nn.LSTM)(projection, hidden, num_layers=1, batch_first=True)
        self.norm = nn.Sequential(nn.Linear(hidden, bottleneck), nn.Tanh())
        self.head = nn.Sequential(nn.Linear(bottleneck, head_dim), nn.SiLU(), nn.Dropout(.1), nn.Linear(head_dim, output_dim))

    def forward(self, x, state=None):
        z, state = self.rnn(self.proj(x), state)
        return self.head(self.norm(z)).squeeze(-1), state
