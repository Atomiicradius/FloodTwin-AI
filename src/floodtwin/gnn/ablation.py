"""GNN ablations with repeated seeds (technical-specs §5.9: "Run an ablation without physics terms").

    PYTHONPATH=src python -m floodtwin.gnn.ablation --config experiments/c010_gnn_ablation/config.yaml

Each named run changes one thing against the baseline (a loss term, or ``n_layers: 0`` = no
message passing, i.e. a per-node MLP that ignores the drains). Every run is trained once per
seed on the same split, so differences can be compared with seed-to-seed spread.
Writes ``ablation_runs.csv`` (one row per run and seed), ``ablation_summary.csv`` and a manifest.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from floodtwin.gnn.graph import load_fixed_graph, load_scenarios
from floodtwin.gnn.model import LossWeights
from floodtwin.gnn.provenance import common_manifest, dataset_provenance, n_parameters, resolve_dir
from floodtwin.gnn.train import TrainConfig, evaluate, train_model
from floodtwin.uncertainty._role_b import load_events_config, load_parameter_ranges, sha256_json

log = logging.getLogger(__name__)

SUMMARY_METRICS = [
    "node_volume_mae_m3",
    "total_volume_rel_error_median",
    "total_volume_rel_error_p90",
    "flooded_node_f1",
    "surcharge_accuracy",
    "violation_flooded_not_surcharged",
    "violation_less_rain_more_total",
    "train_time_s",
]


def summarize(runs: pd.DataFrame) -> pd.DataFrame:
    """Mean, standard deviation, min and max over seeds for each named run."""
    g = runs.groupby("name", sort=False)[SUMMARY_METRICS]
    out = pd.concat({"mean": g.mean(), "sd": g.std(ddof=1), "min": g.min(), "max": g.max()}, axis=1)
    out.columns = [f"{m}_{stat}" for stat, m in out.columns]
    out.insert(0, "n_seeds", runs.groupby("name", sort=False).size())
    return out.reset_index()


def run(
    config_path: Path, results_dir: Path = Path("results"), data_root: Path | None = None
) -> Path:
    """Execute the ablation described by ``config_path``."""
    start = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    raw = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    c = raw["ablation"]
    out = Path(results_dir) / c["exp_id"]
    out.mkdir(parents=True, exist_ok=True)
    ranges = load_parameter_ranges()
    events = load_events_config()
    param_names = sorted(ranges)
    data_dir = resolve_dir(c["dataset_dir"], data_root)
    node_order = sorted(
        pd.read_parquet(data_dir / "nodes.parquet", columns=["node_id"])["node_id"].unique()
    )
    graph = load_fixed_graph(Path(c["catchment_dir"]), node_order)
    data = load_scenarios(data_dir, graph, ranges, events, param_names)
    n_glob = data.globals_.shape[1]
    pr = ranges["rainfall_scale"]
    base_w = LossWeights(
        rain_scale_index=param_names.index("rainfall_scale"),
        rain_scale_min=pr.min_val,
        rain_scale_span=pr.max_val - pr.min_val,
        rain_amount_indices=(n_glob - 2, n_glob - 1),
        **c.get("loss", {}),
    )
    base_t = TrainConfig(**c.get("train", {}))

    perm = np.random.default_rng(int(c["split_seed"])).permutation(len(data))
    n_test, n_val = int(c["n_test"]), int(c["n_val"])
    test = data.subset(perm[:n_test])
    val = data.subset(perm[n_test : n_test + n_val])
    pool_i = perm[n_test + n_val :]

    rows, n_params = [], {}
    for spec in c["runs"]:
        name, n = spec["name"], int(spec["n_train"])
        if n > len(pool_i):
            raise ValueError(f"{name}: n_train {n} > {len(pool_i)} available")
        w = replace(base_w, **spec.get("physics", {}))
        for seed in spec.get("seeds", c["seeds"]):
            tcfg = replace(base_t, **{**spec.get("train", {}), "seed": int(seed)})
            model, info = train_model(graph, data.subset(pool_i[:n]), val, w, tcfg)
            n_params[name] = n_parameters(model)
            ev = evaluate(model, graph, test, w)
            rows.append(
                {
                    "name": name,
                    "seed": int(seed),
                    "n_train": n,
                    "n_layers": tcfg.n_layers,
                    "consistency": w.consistency,
                    "monotone_rain": w.monotone_rain,
                    "epochs": info["epochs"],
                    "train_time_s": info["train_time_s"],
                    **ev,
                }
            )
            log.info(
                "%s seed=%s: node MAE %.0f m3, total rel err %.3f (%.0f s)",
                name,
                seed,
                ev["node_volume_mae_m3"],
                ev["total_volume_rel_error_median"],
                info["train_time_s"],
            )
            pd.DataFrame(rows).to_csv(out / "ablation_runs.csv", index=False)  # keep partials
    runs = pd.DataFrame(rows)
    summ = summarize(runs)
    summ["model_parameters"] = summ["name"].map(n_params)
    summ.to_csv(out / "ablation_summary.csv", index=False)

    catch = Path(c["catchment_dir"])
    prov = dataset_provenance(data_dir)
    manifest = {
        "exp_id": c["exp_id"],
        "run_id": c["exp_id"],
        "exp_class": prov["exp_class"],
        "exp_class_note": "B_synthetic: synthetic storms and provisional ranges (P11).",
        "config": raw,
        "config_hash": sha256_json(raw),
        "network_version": prov["network_version"],
        "model_version": prov["model_version"],
        "seed": {"split": int(c["split_seed"]), "train": [int(s) for s in c["seeds"]]},
        "dataset": {"dir": str(data_dir), "scenarios": len(data), "provenance": prov},
        "splits": {"test": n_test, "val": n_val, "pool": len(pool_i)},
        "model_parameters": n_params,
        **common_manifest(
            [
                catch / "gnn_node_features.parquet",
                catch / "gnn_edge_features.parquet",
                data_dir / "nodes.parquet",
                data_dir / "run_specs.csv",
            ],
            base_t.threads,
        ),
        "start_time_utc": start.isoformat(),
        "end_time_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_s": round(time.perf_counter() - t0, 1),
    }
    (out / "ablation_manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str), encoding="utf-8"
    )
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Role C Phase 5: GNN ablations over seeds.")
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--results-dir", type=Path, default=Path("results"))
    ap.add_argument("--data-root", type=Path, default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    run(args.config, args.results_dir, args.data_root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
