"""Seeded training, prediction and error metrics for the GNN surrogate."""

from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass

import numpy as np
import torch

from floodtwin.gnn.graph import FixedGraph, ScenarioArrays
from floodtwin.gnn.model import FloodGNN, LossWeights, loss_terms, lower_rainfall

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrainConfig:
    """Hyper-parameters (one fixed setting; no architecture sweep, per the plan's fallback)."""

    hidden: int = 64
    n_layers: int = 4
    lr: float = 2e-3
    weight_decay: float = 1e-5
    batch_size: int = 32
    max_epochs: int = 300
    patience: int = 30
    seed: int = 0
    threads: int = 8


def _tensors(graph: FixedGraph) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    return (
        torch.tensor(graph.node_static, dtype=torch.float32),
        torch.tensor(graph.edge_static, dtype=torch.float32),
        torch.tensor(graph.edge_index, dtype=torch.long),
    )


def train_model(
    graph: FixedGraph,
    train: ScenarioArrays,
    val: ScenarioArrays,
    weights: LossWeights,
    cfg: TrainConfig,
) -> tuple[FloodGNN, dict]:
    """Train with Adam and early stopping on validation volume loss.

    Returns:
        ``(model, info)``; ``info`` has ``train_time_s``, ``epochs``, ``best_val_volume_mse``
        and the per-epoch history. The returned model holds the best validation weights.
    """
    torch.manual_seed(cfg.seed)
    torch.set_num_threads(cfg.threads)
    gen = torch.Generator().manual_seed(cfg.seed)
    ns, es, ei = _tensors(graph)
    model = FloodGNN(ns.shape[1], es.shape[1], train.globals_.shape[1], cfg.hidden, cfg.n_layers)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=10)
    g_tr = torch.tensor(train.globals_, dtype=torch.float32)
    yv_tr = torch.tensor(train.y_log_volume, dtype=torch.float32)
    ys_tr = torch.tensor(train.y_surcharged, dtype=torch.float32)
    g_va = torch.tensor(val.globals_, dtype=torch.float32)
    yv_va = torch.tensor(val.y_log_volume, dtype=torch.float32)

    best, best_state, bad, history = float("inf"), None, 0, []
    t0 = time.perf_counter()
    epoch = 0
    for epoch in range(1, cfg.max_epochs + 1):
        model.train()
        perm = torch.randperm(len(train), generator=gen)
        for i in range(0, len(train), cfg.batch_size):
            idx = perm[i : i + cfg.batch_size]
            terms = loss_terms(model, ns, es, ei, g_tr[idx], yv_tr[idx], ys_tr[idx], weights)
            opt.zero_grad()
            terms["total"].backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            pv, _ = model(ns, es, ei, g_va)
            val_mse = float(torch.nn.functional.mse_loss(pv, yv_va))
        sched.step(val_mse)
        history.append({"epoch": epoch, "val_volume_mse": val_mse})
        if val_mse < best - 1e-5:
            best, bad = val_mse, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= cfg.patience:
                break
    train_time = time.perf_counter() - t0
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    return model, {
        "train_time_s": train_time,
        "epochs": epoch,
        "best_val_volume_mse": best,
        "history": history,
        "config": asdict(cfg),
        "weights": asdict(weights),
    }


def predict(
    model: FloodGNN, graph: FixedGraph, globals_: np.ndarray, batch_size: int = 1024
) -> tuple[np.ndarray, np.ndarray, float]:
    """Predict flood volume (m³) and surcharge probability for every scenario.

    Returns:
        ``(volume_m3 (S, N), p_surcharge (S, N), seconds)``; ``seconds`` is pure inference
        wall-clock time (no data loading), used as ``N · T_inference`` in the benchmark.
    """
    ns, es, ei = _tensors(graph)
    g = torch.tensor(globals_, dtype=torch.float32)
    vols, probs = [], []
    t0 = time.perf_counter()
    with torch.no_grad():
        for i in range(0, len(g), batch_size):
            pv, ps = model(ns, es, ei, g[i : i + batch_size])
            vols.append(torch.expm1(pv).numpy())
            probs.append(torch.sigmoid(ps).numpy())
    secs = time.perf_counter() - t0
    return np.vstack(vols), np.vstack(probs), secs


def evaluate(
    model: FloodGNN,
    graph: FixedGraph,
    data: ScenarioArrays,
    weights: LossWeights,
    flood_threshold_m3: float = 1.0,
) -> dict:
    """Error metrics on ``data`` (sizes included, per AGENTS.md reporting rules)."""
    vol, prob, secs = predict(model, graph, data.globals_)
    true = np.expm1(data.y_log_volume)
    err = vol - true
    tot_t, tot_p = true.sum(1), vol.sum(1)
    rel_tot = np.abs(tot_p - tot_t) / np.maximum(tot_t, 1.0)
    fl_t, fl_p = true > flood_threshold_m3, vol > flood_threshold_m3
    tp = float((fl_t & fl_p).sum())
    prec = tp / max(float(fl_p.sum()), 1.0)
    rec = tp / max(float(fl_t.sum()), 1.0)
    sur_p = prob > 0.5
    ns, es, ei = _tensors(graph)
    with torch.no_grad():
        g = torch.tensor(data.globals_, dtype=torch.float32)
        low, _ = model(ns, es, ei, lower_rainfall(g, weights))
        tot_low = torch.expm1(low).sum(1).numpy()
    return {
        "n_scenarios": len(data),
        "n_node_values": int(true.size),
        "node_volume_mae_m3": float(np.abs(err).mean()),
        "node_volume_rmse_m3": float(np.sqrt((err**2).mean())),
        "node_volume_mae_flooded_m3": float(np.abs(err[fl_t]).mean()) if fl_t.any() else None,
        "total_volume_rel_error_median": float(np.median(rel_tot)),
        "total_volume_rel_error_p90": float(np.quantile(rel_tot, 0.9)),
        "total_volume_mean_true_m3": float(tot_t.mean()),
        "flooded_node_precision": prec,
        "flooded_node_recall": rec,
        "flooded_node_f1": 2 * prec * rec / max(prec + rec, 1e-12),
        "surcharge_accuracy": float((sur_p == (data.y_surcharged > 0.5)).mean()),
        # physics checks on predictions (fraction of cases violating them)
        "violation_flooded_not_surcharged": float((fl_p & ~sur_p).mean()),
        "violation_less_rain_more_total": float((tot_low > tot_p * 1.001 + 1.0).mean()),
        "inference_s_per_scenario": secs / max(len(data), 1),
    }
