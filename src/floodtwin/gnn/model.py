"""Edge-conditioned message-passing GNN on a fixed graph, plus its loss terms.

Because the topology never changes (technical-specs §5.9), batches are dense tensors
``(B, N, F)`` and message passing uses one fixed ``edge_index``. That needs only plain
PyTorch (``index_add_``), with no graph-library dependency.

Outputs per node:
- ``log_volume``: predicted ``log1p(flood_volume_m3)``, made non-negative with softplus,
  so a negative flood volume cannot be predicted at all (the non-negativity constraint
  holds structurally, not through a penalty);
- ``surcharge_logit``: logit of the surcharge flag.

Loss = prediction loss (+ physics terms when ``physics=True``). Each physics term is
used only because it can be justified for *this* model:

- ``consistency``: Role B's runner marks a node ``surcharged`` whenever it floods
  (``runner.py``: ``if q_flood > 0: surcharged = True``). So "flooded but not surcharged"
  is impossible, and predicting it is penalised.
- ``monotone_rain``: in experiment c004, total flood volume rose with ``rainfall_scale``
  in 16/16 sweeps. Lowering only the rainfall feature must therefore not raise the
  predicted *catchment total*. Per-node monotonicity is **not** imposed, because one node
  was non-monotonic in c004.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn


class EdgeConv(nn.Module):
    """One message-passing step: m_ij = MLP([h_i, h_j, e_ij]); h_j += MLP([h_j, Σ_i m_ij])."""

    def __init__(self, hidden: int, edge_dim: int) -> None:
        super().__init__()
        self.msg = nn.Sequential(nn.Linear(2 * hidden + edge_dim, hidden), nn.SiLU(),
                                 nn.Linear(hidden, hidden))
        self.upd = nn.Sequential(nn.Linear(2 * hidden, hidden), nn.SiLU(),
                                 nn.Linear(hidden, hidden))
        self.norm = nn.LayerNorm(hidden)

    def forward(self, h: torch.Tensor, edge_index: torch.Tensor, e: torch.Tensor) -> torch.Tensor:
        src, dst = edge_index
        b = h.shape[0]
        m = self.msg(torch.cat([h[:, src], h[:, dst], e.expand(b, -1, -1)], dim=-1))
        agg = torch.zeros_like(h).index_add_(1, dst, m)
        return self.norm(h + self.upd(torch.cat([h, agg], dim=-1)))


class FloodGNN(nn.Module):
    """Encoder → ``n_layers`` EdgeConv steps → two per-node heads."""

    def __init__(self, node_dim: int, edge_dim: int, global_dim: int, hidden: int = 64,
                 n_layers: int = 4) -> None:
        super().__init__()
        self.enc = nn.Sequential(nn.Linear(node_dim + global_dim, hidden), nn.SiLU(),
                                 nn.Linear(hidden, hidden))
        self.layers = nn.ModuleList(EdgeConv(hidden, edge_dim) for _ in range(n_layers))
        self.head_vol = nn.Sequential(nn.Linear(hidden + global_dim, hidden), nn.SiLU(),
                                      nn.Linear(hidden, 1))
        self.head_sur = nn.Sequential(nn.Linear(hidden + global_dim, hidden), nn.SiLU(),
                                      nn.Linear(hidden, 1))

    def forward(self, node_static: torch.Tensor, edge_static: torch.Tensor,
                edge_index: torch.Tensor, g: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Args: node_static ``(N, Fn)``, edge_static ``(E, Fe)``, g ``(B, G)``.

        Returns ``(log_volume, surcharge_logit)``, each ``(B, N)``.
        """
        b, n = g.shape[0], node_static.shape[0]
        gn = g[:, None, :].expand(b, n, -1)
        h = self.enc(torch.cat([node_static.expand(b, -1, -1), gn], dim=-1))
        for layer in self.layers:
            h = layer(h, edge_index, edge_static)
        z = torch.cat([h, gn], dim=-1)
        return nn.functional.softplus(self.head_vol(z)).squeeze(-1), self.head_sur(z).squeeze(-1)


@dataclass(frozen=True)
class LossWeights:
    """Weights of the loss terms; physics terms are 0 for the baseline model."""

    surcharge: float = 0.5
    consistency: float = 0.0
    monotone_rain: float = 0.0
    flooded_log_threshold: float = 0.6931  # log1p(1 m³): the flood threshold of the summaries
    rain_step: float = 0.1                 # rainfall is lowered by this fraction (10 %)
    rain_scale_index: int = -1             # column of the [0, 1]-scaled rainfall_scale in g
    rain_scale_min: float = 0.7            # rainfall_scale range (from ranges.yaml)
    rain_scale_span: float = 0.6
    rain_amount_indices: tuple[int, ...] = (-2, -1)  # scaled rainfall total and peak in g


def lower_rainfall(g: torch.Tensor, w: LossWeights) -> torch.Tensor:
    """Copy of ``g`` with rainfall lowered by ``w.rain_step`` in every rain-related column.

    The sampled multiplier ``s`` becomes ``s * (1 - step)`` (re-scaled to [0, 1]), and the
    scaled rainfall total and peak are multiplied by ``1 - step``, so the inputs stay
    mutually consistent.
    """
    g_low = g.clone()
    k = 1.0 - w.rain_step
    s = w.rain_scale_min + w.rain_scale_span * g[:, w.rain_scale_index]
    g_low[:, w.rain_scale_index] = (s * k - w.rain_scale_min) / w.rain_scale_span
    for i in w.rain_amount_indices:
        g_low[:, i] = g[:, i] * k
    return g_low


def loss_terms(model: FloodGNN, node_static: torch.Tensor, edge_static: torch.Tensor,
               edge_index: torch.Tensor, g: torch.Tensor, y_vol: torch.Tensor,
               y_sur: torch.Tensor, w: LossWeights) -> dict[str, torch.Tensor]:
    """All loss components for one batch; ``total`` is their weighted sum."""
    pv, ps = model(node_static, edge_static, edge_index, g)
    out = {
        "volume": nn.functional.mse_loss(pv, y_vol),
        "surcharge": nn.functional.binary_cross_entropy_with_logits(ps, y_sur),
    }
    total = out["volume"] + w.surcharge * out["surcharge"]
    if w.consistency > 0:
        flooded = torch.sigmoid(10.0 * (pv - w.flooded_log_threshold))
        out["consistency"] = (flooded * (1.0 - torch.sigmoid(ps))).mean()
        total = total + w.consistency * out["consistency"]
    if w.monotone_rain > 0:
        g_low = lower_rainfall(g, w)
        pv_low, _ = model(node_static, edge_static, edge_index, g_low)
        tot = torch.expm1(pv).sum(dim=1)
        tot_low = torch.expm1(pv_low).sum(dim=1)
        rel = torch.relu(tot_low - tot) / (tot.detach().abs() + 1.0)
        out["monotone_rain"] = rel.mean()
        total = total + w.monotone_rain * out["monotone_rain"]
    out["total"] = total
    return out
