"""Phase 5 driver: learning curves, extrapolation tests, break-even and SWMM re-verification.

    PYTHONPATH=src python -m floodtwin.gnn.run --config experiments/c008_gnn_benchmark/config.yaml

Reads SWMM ensembles made by ``floodtwin.uncertainty.experiment`` (training data and a
separate screening pool) and writes everything to ``results/<exp_id>/``.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import yaml

from floodtwin.gnn.benchmark import CostModel, cost_curves, summary
from floodtwin.gnn.graph import ScenarioArrays, load_fixed_graph, load_scenarios
from floodtwin.gnn.model import LossWeights
from floodtwin.gnn.provenance import (
    common_manifest,
    dataset_provenance,
    n_parameters,
    resolve_dir,
)
from floodtwin.gnn.train import TrainConfig, evaluate, predict, train_model
from floodtwin.uncertainty._role_b import load_events_config, load_parameter_ranges, sha256_json

log = logging.getLogger(__name__)


def _ensemble_cost(results_dir: Path) -> dict[str, float]:
    """Wall-clock cost per SWMM run of an ensemble.

    Uses the span from the first run's start to the last run's end (from the per-run
    manifests) divided by the number of runs, so process-pool start-up and analysis time
    are not counted as SWMM time.
    """
    m = json.loads((Path(results_dir) / "experiment_manifest.json").read_text(encoding="utf-8"))
    idx = pd.read_csv(Path(results_dir) / "runs" / "run_index.csv")
    starts, ends = [], []
    for sid in idx["scenario_id"]:
        rm = json.loads(
            (Path(results_dir) / "runs" / sid / "manifest.json").read_text(encoding="utf-8")
        )
        starts.append(pd.Timestamp(rm["start_time_utc"]))
        ends.append(pd.Timestamp(rm["end_time_utc"]))
    span = (max(ends) - min(starts)).total_seconds()
    return {
        "wall_s_per_run": span / len(idx),
        "median_single_run_s": float(idx["runtime_s"].median()),
        "workers": float(m["hardware"]["workers"]),
        "n_runs": float(len(idx)),
        "exp_class": m["exp_class"],
    }


def _weights(
    base: dict, physics: dict | None, param_names: Sequence[str], ranges: dict, n_globals: int
) -> LossWeights:
    pr = ranges["rainfall_scale"]
    kw = dict(base)
    kw.update(physics or {})
    return LossWeights(
        rain_scale_index=list(param_names).index("rainfall_scale"),
        rain_scale_min=pr.min_val,
        rain_scale_span=pr.max_val - pr.min_val,
        rain_amount_indices=(n_globals - 2, n_globals - 1),
        **kw,
    )


def run(
    config_path: Path, results_dir: Path = Path("results"), data_root: Path | None = None
) -> Path:
    """Execute the Phase 5 benchmark described by ``config_path``.

    Args:
        data_root: If given, config paths ``results/<exp>`` are read from ``data_root/<exp>``.
    """
    start = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    raw = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    c = raw["gnn"]
    out = Path(results_dir) / c["exp_id"]
    out.mkdir(parents=True, exist_ok=True)
    ranges = load_parameter_ranges()
    events = load_events_config()
    param_names = sorted(ranges)

    data_dir = resolve_dir(c["dataset_dir"], data_root)
    timing_dir = resolve_dir(c.get("swmm_timing_dir", c["dataset_dir"]), data_root)
    node_order = sorted(
        pd.read_parquet(data_dir / "nodes.parquet", columns=["node_id"])["node_id"].unique()
    )
    graph = load_fixed_graph(Path(c["catchment_dir"]), node_order)
    data = load_scenarios(data_dir, graph, ranges, events, param_names)
    n_glob = data.globals_.shape[1]
    tcfg = TrainConfig(**c.get("train", {}))
    base_w = c.get("loss", {})
    all_variants = {
        "baseline": _weights(base_w, None, param_names, ranges, n_glob),
        "physics": _weights(base_w, c.get("physics_weights"), param_names, ranges, n_glob),
    }
    variants = {k: all_variants[k] for k in c.get("variants", ["baseline", "physics"])}
    cost = _ensemble_cost(data_dir)
    # SWMM cost per run is taken from an ensemble run with nothing else on the machine
    # (config ``swmm_timing_dir``), so contention while building the training set does not
    # make SWMM look slower than it is.
    timing = _ensemble_cost(timing_dir)
    log.info(
        "data: %d scenarios, %d nodes, %d directed edges; SWMM %.2f s/run wall-clock",
        len(data),
        graph.n_nodes,
        graph.edge_index.shape[1],
        timing["wall_s_per_run"],
    )

    rng = np.random.default_rng(int(c["split_seed"]))
    perm = rng.permutation(len(data))
    n_test, n_val = int(c["n_test"]), int(c["n_val"])
    test_i, val_i, pool_i = perm[:n_test], perm[n_test : n_test + n_val], perm[n_test + n_val :]
    test, val = data.subset(test_i), data.subset(val_i)
    rows: list[dict[str, Any]] = []
    models: dict[tuple[str, int], Any] = {}

    def record(split: str, variant: str, n_train: int, model, info, test_set: ScenarioArrays):
        ev = evaluate(model, graph, test_set, variants[variant])
        rows.append(
            {
                "split": split,
                "variant": variant,
                "n_train": n_train,
                "train_time_s": info["train_time_s"],
                "epochs": info["epochs"],
                **ev,
            }
        )
        log.info(
            "%s/%s n=%d: node MAE %.0f m3, total rel err %.3f, flooded F1 %.3f (%.0f s)",
            split,
            variant,
            n_train,
            ev["node_volume_mae_m3"],
            ev["total_volume_rel_error_median"],
            ev["flooded_node_f1"],
            info["train_time_s"],
        )

    # 1. learning curves on a random scenario split
    for n in c["learning_curve_sizes"]:
        if n > len(pool_i):
            raise ValueError(f"learning-curve size {n} > {len(pool_i)} available")
        train = data.subset(pool_i[:n])
        for variant, w in variants.items():
            model, info = train_model(graph, train, val, w, tcfg)
            models[(variant, n)] = (model, info)
            record("random", variant, n, model, info, test)

    # 2. extrapolation (optional): unseen storm, and unseen rainfall region
    ext = c.get("extrapolation") or {}
    splits = []
    if ext.get("heldout_event"):
        is_ev = data.event_ids == ext["heldout_event"]
        splits.append((f"heldout_event:{ext['heldout_event']}", ~is_ev, is_ev))
    if ext.get("rainfall_scale_above") is not None:
        cut = float(ext["rainfall_scale_above"])
        splits.append(
            (f"rainfall_scale>{cut}", data.rainfall_scale <= cut, data.rainfall_scale > cut)
        )
    for split, train_mask, test_mask in splits:
        tr = np.array([i for i in pool_i if train_mask[i]])
        va = np.array([i for i in val_i if train_mask[i]])
        te = np.where(test_mask)[0]
        for variant, w in variants.items():
            model, info = train_model(graph, data.subset(tr), data.subset(va), w, tcfg)
            record(split, variant, len(tr), model, info, data.subset(te))
    lc = pd.DataFrame(rows)
    lc.to_csv(out / "gnn_metrics.csv", index=False)

    # 3. break-even per trained model (random split)
    be_rows, curves = [], []
    t_swmm = timing["wall_s_per_run"]
    for (variant, n), (_model, info) in models.items():
        r = lc[(lc.split == "random") & (lc.variant == variant) & (lc.n_train == n)].iloc[0]
        cm = CostModel(
            t_swmm=t_swmm,
            t_inference=float(r["inference_s_per_scenario"]),
            t_training_data=(n + n_val) * t_swmm,
            t_training=float(info["train_time_s"]),
            verify_fraction=float(c["verify_fraction"]),
            verify_min=int(c["verify_min"]),
        )
        s = summary(cm)
        be_rows.append(
            {
                "variant": variant,
                "n_train": n,
                "node_volume_mae_m3": r["node_volume_mae_m3"],
                "total_volume_rel_error_median": r["total_volume_rel_error_median"],
                **s,
            }
        )
        cc = cost_curves(cm, np.unique(np.geomspace(10, 1e6, 60).astype(int)))
        cc["variant"], cc["n_train"] = variant, n
        curves.append(cc)
    be = pd.DataFrame(be_rows)
    be.to_csv(out / "break_even.csv", index=False)
    pd.concat(curves).to_csv(out / "cost_curves.csv", index=False)

    # 4. screening + SWMM re-verification on an independent pool
    scr: dict[str, Any] = {}
    if c.get("screening"):
        s_cfg = c["screening"]
        pool_dir = resolve_dir(s_cfg["pool_dir"], data_root)
        pool = load_scenarios(pool_dir, graph, ranges, events, param_names)
        best_n = max(c["learning_curve_sizes"])
        model, _ = models[(s_cfg.get("variant", "physics"), best_n)]
        torch.save(model.state_dict(), out / "screening_model.pt")
        vol, _, secs = predict(model, graph, pool.globals_)
        pred_tot = vol.sum(1)
        true_tot = np.expm1(pool.y_log_volume).sum(1)
        k = int(s_cfg["top_k"])
        top_pred = set(np.argsort(-pred_tot)[:k])
        top_true = set(np.argsort(-true_tot)[:k])
        from scipy.stats import spearmanr

        sel = np.array(sorted(top_pred))
        scr = {
            "pool_size": len(pool),
            "top_k": k,
            "model": f"{s_cfg.get('variant', 'physics')}/n={best_n}",
            "top_k_overlap": len(top_pred & top_true) / k,
            "spearman_total_volume": float(spearmanr(pred_tot, true_tot).statistic),
            "screened_rel_error_median": float(
                np.median(np.abs(pred_tot[sel] - true_tot[sel]) / np.maximum(true_tot[sel], 1.0))
            ),
            "gnn_screen_seconds": secs,
            "pool_exp_class": _ensemble_cost(pool_dir)["exp_class"],
        }
        pd.DataFrame(
            {"scenario_id": pool.scenario_ids, "pred_total_m3": pred_tot, "swmm_total_m3": true_tot}
        ).to_csv(out / "screening_pool.csv", index=False)

    catch = Path(c["catchment_dir"])
    inputs = [
        catch / "gnn_node_features.parquet",
        catch / "gnn_edge_features.parquet",
        data_dir / "nodes.parquet",
        data_dir / "run_specs.csv",
    ]
    any_model = next(iter(models.values()))[0]
    prov = dataset_provenance(data_dir)
    manifest = {
        "exp_id": c["exp_id"],
        "run_id": c["exp_id"],
        "exp_class": cost["exp_class"],
        "exp_class_note": "B_synthetic: synthetic storms and provisional ranges; tests the method "
        "only, not validation (P11). GNN numbers never replace SWMM (P9).",
        "config": raw,
        "config_hash": sha256_json(raw),
        "network_version": prov["network_version"],
        "model_version": prov["model_version"],
        "seed": {"split": int(c["split_seed"]), "train": tcfg.seed},
        "graph": {
            "nodes": graph.n_nodes,
            "directed_edges": int(graph.edge_index.shape[1]),
            "topology": "network_v2 mapped links only (fixed)",
        },
        "model_parameters": n_parameters(any_model),
        "dataset": {
            "dir": str(data_dir),
            "scenarios": len(data),
            "swmm_cost": cost,
            "provenance": prov,
        },
        "swmm_timing": {"dir": str(timing_dir), **timing},
        "splits": {"test": n_test, "val": n_val, "pool": len(pool_i), "seed": int(c["split_seed"])},
        "break_even": be.round(4).to_dict("records"),
        "screening": scr,
        **common_manifest(inputs, tcfg.threads),
        "start_time_utc": start.isoformat(),
        "end_time_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_s": round(time.perf_counter() - t0, 1),
    }
    (out / "gnn_manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str), encoding="utf-8"
    )
    from floodtwin.gnn.result_files import write_gnn_benchmark

    write_gnn_benchmark(out)  # §6.8 file (skipped when there is no held-out test)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Role C Phase 5: GNN surrogate benchmark.")
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--results-dir", type=Path, default=Path("results"))
    ap.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="read config paths results/<exp> from <data-root>/<exp> instead",
    )
    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    run(args.config, args.results_dir, args.data_root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
