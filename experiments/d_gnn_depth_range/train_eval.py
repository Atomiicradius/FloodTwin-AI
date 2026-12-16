"""Train Role C's GNN on depth-range subsets and test it on held-out storm depths.

Protocol: ``PROTOCOL.md`` (fixed before any training). Only Role C's public functions are used
(``load_fixed_graph``, ``load_scenarios``, ``train_model``, ``predict``, ``evaluate``,
``LossWeights``, ``TrainConfig``); nothing in ``gnn/`` or ``uncertainty/`` is edited.

    python experiments/d_gnn_depth_range/train_eval.py --data-root <ensembles dir> --out <dir>

Class B_synthetic. Test sets are used only for the final metrics.
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from floodtwin.common import get_git_info, get_software_versions, sha256_file
from floodtwin.gnn.graph import ScenarioArrays, load_fixed_graph, load_scenarios
from floodtwin.gnn.model import LossWeights
from floodtwin.gnn.train import TrainConfig, evaluate, predict, train_model
from floodtwin.swmm.params import load_parameter_ranges
from floodtwin.swmm.rainfall import load_events_config

log = logging.getLogger("d_gnn_depth_range")

EXP = Path("experiments/d_gnn_depth_range")
RANGES = EXP / "ranges_wide_train.yaml"
CATCHMENT = Path("data/processed/domlur_a25_b13")
SPLIT_SEED = 20270131
VAL_FRACTION = 0.15
BANDS = [(105.0, 115.0), (125.0, 135.0), (145.0, 155.0)]  # removed from training pool (PROTOCOL)
HELD_OUT = {  # set id -> label
    "d002_ho110": "110 mm",
    "d003_ho130eq": "130 mm (consistent features)",
    "d004_ho130orig": "130 mm (original syn_ext inputs)",
    "d005_ho150": "150 mm",
    "d006_ho230": "230 mm (outside range)",
}
IN_RANGE_SETS = ("d002_ho110", "d003_ho130eq", "d005_ho150")
CURVE_SET = "d007_curve"
CURVE_BINS = np.arange(40, 241, 20)
# point -> (depth_lo, depth_hi, subsample_to_narrow_size, seed)
POINTS = {
    "narrow": (56.0, 104.0, False, 20270132),
    "wide_matched": (40.0, 200.0, True, 20270132),
    "mid": (40.0, 140.0, False, 20270132),
    "full": (40.0, 200.0, False, 20270132),
    "full_r1": (40.0, 200.0, False, 20270133),
    "full_r2": (40.0, 200.0, False, 20270134),
    "full_r3": (40.0, 200.0, False, 20270135),
}


def depth_mm(data: ScenarioArrays, events: dict) -> np.ndarray:
    """Storm depth of each scenario: event total x rainfall_scale (mm)."""
    totals = np.array([events[e].total_rain_mm for e in data.event_ids], dtype=float)
    return totals * data.rainfall_scale


def total_errors(model, graph, data: ScenarioArrays) -> pd.DataFrame:
    """Per-scenario true and predicted catchment-total flood volume (m3)."""
    vol, _, _ = predict(model, graph, data.globals_)
    true = np.expm1(data.y_log_volume).sum(1)
    pred = vol.sum(1)
    return pd.DataFrame(
        {
            "scenario_id": data.scenario_ids,
            "true_m3": true,
            "pred_m3": pred,
            "rel_error": np.abs(pred - true) / np.maximum(true, 1.0),
            "signed_error": (pred - true) / np.maximum(true, 1.0),
        }
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--threads", type=int, default=10)
    ap.add_argument("--only", nargs="*", help="subset of points (default all)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    args.out.mkdir(parents=True, exist_ok=True)
    t_start, t0 = datetime.now(timezone.utc), time.perf_counter()

    ranges = load_parameter_ranges(RANGES)
    events = load_events_config()
    param_names = sorted(ranges)
    train_dir = args.data_root / "d001_train"
    node_order = sorted(
        pd.read_parquet(train_dir / "nodes.parquet", columns=["node_id"])["node_id"].unique()
    )
    graph = load_fixed_graph(CATCHMENT, node_order)
    sets = {
        name: load_scenarios(args.data_root / name, graph, ranges, events, param_names)
        for name in ["d001_train", *HELD_OUT, CURVE_SET]
    }
    requested = {n: int(len(pd.read_csv(args.data_root / n / "run_specs.csv"))) for n in sets}
    usable = {n: len(s) for n, s in sets.items()}
    log.info("usable / requested runs: %s", {n: f"{usable[n]}/{requested[n]}" for n in sets})

    # ---- training pool and validation split (training storms only) ----
    pool_all = sets["d001_train"]
    d_all = depth_mm(pool_all, events)
    in_band = np.zeros(len(pool_all), bool)
    for lo, hi in BANDS:
        in_band |= (d_all >= lo) & (d_all <= hi)
    pool_idx = np.where(~in_band)[0]
    rng = np.random.default_rng(SPLIT_SEED)
    perm = rng.permutation(pool_idx)
    n_val = int(round(VAL_FRACTION * len(perm)))
    val_idx, train_idx = perm[:n_val], perm[n_val:]
    log.info(
        "pool %d runs (band-removed %d), train %d, val %d",
        len(pool_idx),
        int(in_band.sum()),
        len(train_idx),
        len(val_idx),
    )

    def in_range(idx: np.ndarray, lo: float, hi: float) -> np.ndarray:
        return idx[(d_all[idx] >= lo) & (d_all[idx] <= hi)]

    n_narrow_tr = len(in_range(train_idx, 56.0, 104.0))
    n_narrow_va = len(in_range(val_idx, 56.0, 104.0))
    weights = LossWeights(surcharge=0.5)  # baseline: prediction loss only
    rows, per_scen, curve_rows, point_info = [], [], [], {}

    for point, (lo, hi, matched, seed) in POINTS.items():
        if args.only and point not in args.only:
            continue
        tr, va = in_range(train_idx, lo, hi), in_range(val_idx, lo, hi)
        if matched:
            sub = np.random.default_rng(SPLIT_SEED + 1)
            tr = np.sort(sub.choice(tr, n_narrow_tr, replace=False))
            va = np.sort(sub.choice(va, n_narrow_va, replace=False))
        cfg = TrainConfig(
            hidden=64,
            n_layers=4,
            lr=0.002,
            batch_size=32,
            max_epochs=300,
            patience=30,
            seed=seed,
            threads=args.threads,
        )
        log.info(
            "train %s: depth %.0f-%.0f mm, n_train=%d n_val=%d seed=%d",
            point,
            lo,
            hi,
            len(tr),
            len(va),
            seed,
        )
        model, info = train_model(graph, pool_all.subset(tr), pool_all.subset(va), weights, cfg)
        point_info[point] = {
            "depth_range_mm": [lo, hi],
            "n_train": int(len(tr)),
            "n_val": int(len(va)),
            "seed": seed,
            "epochs": int(info["epochs"]),
            "train_time_s": round(info["train_time_s"], 1),
            "best_val_volume_mse": info["best_val_volume_mse"],
        }
        tests = {n: sets[n] for n in HELD_OUT}
        for name, data in tests.items():
            ev = evaluate(model, graph, data, weights)
            te = total_errors(model, graph, data)
            te.insert(0, "set", name)
            te.insert(1, "point", point)
            per_scen.append(te)
            rows.append(
                {
                    "point": point,
                    "seed": seed,
                    "set": name,
                    "label": HELD_OUT[name],
                    "n_test": len(data),
                    "median_rel_error": float(te["rel_error"].median()),
                    "p90_rel_error": float(te["rel_error"].quantile(0.9)),
                    "median_signed_error": float(te["signed_error"].median()),
                    "node_mae_m3": ev["node_volume_mae_m3"],
                    "flooded_f1": ev["flooded_node_f1"],
                    "mean_true_total_m3": ev["total_volume_mean_true_m3"],
                }
            )
        cur = total_errors(model, graph, sets[CURVE_SET])
        cur["depth_mm"] = depth_mm(sets[CURVE_SET], events)
        cur["bin_lo"] = pd.cut(cur["depth_mm"], CURVE_BINS, right=False, labels=CURVE_BINS[:-1])
        for b, g in cur.groupby("bin_lo", observed=True):
            curve_rows.append(
                {
                    "point": point,
                    "seed": seed,
                    "bin_lo_mm": int(b),
                    "bin_hi_mm": int(b) + 20,
                    "n": len(g),
                    "median_rel_error": float(g["rel_error"].median()),
                    "median_signed_error": float(g["signed_error"].median()),
                }
            )
        r = [x for x in rows if x["point"] == point]
        log.info(
            "  %s medians: %s",
            point,
            {x["set"][:6]: round(x["median_rel_error"], 3) for x in r},
        )
        # write incrementally so a stopped run keeps what finished
        pd.DataFrame(rows).to_csv(args.out / "heldout_metrics.csv", index=False)
        pd.concat(per_scen).to_csv(args.out / "heldout_per_scenario.csv", index=False)
        pd.DataFrame(curve_rows).to_csv(args.out / "depth_curve.csv", index=False)
        (args.out / "points.json").write_text(json.dumps(point_info, indent=2), encoding="utf-8")

    gc, gd = get_git_info()
    manifest = {
        "exp_id": "d_gnn_depth_range",
        "exp_class": "B_synthetic",
        "note": "method test only; not validation (P11); GNN numbers never replace SWMM (P9)",
        "git_commit": gc,
        "git_dirty": gd,
        "split_seed": SPLIT_SEED,
        "val_fraction": VAL_FRACTION,
        "bands_removed_mm": BANDS,
        "runs_requested": requested,
        "runs_usable": usable,
        "pool_runs": int(len(pool_idx)),
        "band_removed_runs": int(in_band.sum()),
        "points": point_info,
        "input_file_hashes": {
            str(RANGES): sha256_file(RANGES),
            **{
                f"{n}/nodes.parquet": sha256_file(args.data_root / n / "nodes.parquet")
                for n in sets
            },
        },
        "software_versions": get_software_versions(),
        "platform": platform.platform(),
        "start_time_utc": t_start.isoformat(),
        "end_time_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_s": round(time.perf_counter() - t0, 1),
    }
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str), encoding="utf-8"
    )
    log.info("done in %.0f s", time.perf_counter() - t0)


if __name__ == "__main__":
    main()
