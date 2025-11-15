"""
offline.core.model_lstm

通用 LSTM 模型定义
"""

import torch
import torch.nn as nn


class LSTMPredictor(nn.Module):
    def __init__(self, input_dim: int, hidden_dim: int = 64, num_layers: int = 2):
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
        )
        self.fc = nn.Linear(hidden_dim, 1)

    def forward(self, x):
        # x: [batch, seq_len, input_dim]
        out, _ = self.lstm(x)
        last_h = out[:, -1, :]  # [batch, hidden_dim]
        pred = self.fc(last_h)  # [batch, 1]
        return pred.squeeze(-1)
