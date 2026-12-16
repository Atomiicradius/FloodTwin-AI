"""Write ``gnn_benchmark.json`` (data-and-contracts.md §6.8, D-008) for the API/dashboard.

    PYTHONPATH=src python -m floodtwin.gnn.result_files --exp-dir results/c008_gnn_benchmark

Built from a finished ``floodtwin.gnn.run`` folder (``gnn_metrics.csv``, ``break_even.csv``,
``gnn_manifest.json``) and validated with Role D's ``validate_gnn_benchmark`` before writing.

How the schema's fields map onto this benchmark (also stated in ``limitations``):

- ``targets``: the held-out tests only (unseen storm, unseen rainfall region), because the
  v1 validator rejects any ``random`` split entry. In-distribution accuracy is in
  ``learning_curve`` (random split, one row per training size).
- ``timing`` describes the most accurate random-split model of ``timing_variant``.
  ``t_verification_s`` is the schema's fixed cost: ``verify_min`` SWMM re-runs. Our report
  scales verification with N (max(verify_min, verify_fraction · N) runs), which gives a slightly
  larger break-even; that figure is in ``break_even_report_n``.
- ``reverification``: the GNN's top-k scenarios on the independent pool, all re-run in SWMM;
  ``agreement_fraction`` is the share of them that are also in SWMM's top-k.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from floodtwin.common.result_schemas import (
    GNN_SCHEMA_VERSION,
    NO_BREAK_EVEN_PHRASE,
    compute_break_even,
    validate_gnn_benchmark,
)

SPLIT_KIND = {"heldout_event": "heldout_event", "rainfall_scale": "heldout_param_region"}


def _split_kind(split: str) -> str | None:
    for prefix, kind in SPLIT_KIND.items():
        if split.startswith(prefix):
            return kind
    return None


def build_gnn_benchmark(exp: Path, timing_variant: str = "baseline") -> dict[str, Any]:
    """Assemble the §6.8 document for one benchmark folder."""
    m = json.loads((exp / "gnn_manifest.json").read_text(encoding="utf-8"))
    cfg = m["config"]["gnn"]
    metrics = pd.read_csv(exp / "gnn_metrics.csv")
    be = pd.read_csv(exp / "break_even.csv")

    targets = []
    for _, r in metrics.iterrows():
        kind = _split_kind(r["split"])
        if kind is None:
            continue
        targets.append(
            {
                "name": "node_flood_volume_m3",
                "unit": "m3",
                "variant": r["variant"],
                "mae": float(r["node_volume_mae_m3"]),
                "rmse": float(r["node_volume_rmse_m3"]),
                "relative_error": float(r["total_volume_rel_error_median"]),
                "relative_error_definition": "median over test scenarios of |predicted − SWMM| / SWMM "
                "catchment-total flood volume",
                "n_test": int(r["n_scenarios"]),
                "split": kind,
                "split_detail": r["split"],
                "n_train": int(r["n_train"]),
            }
        )

    rows = be[be.variant == timing_variant].sort_values("total_volume_rel_error_median")
    best = rows.iloc[0]
    t_swmm = float(best["t_swmm"])
    timing = {
        "t_gen_setup_s": 0.0,
        "t_single_swmm_s": t_swmm,
        "t_training_data_s": float(best["t_training_data"]),
        "t_training_s": float(best["t_training"]),
        "t_inference_s_per_scenario": float(best["t_inference"]),
        "t_verification_s": float(best["verify_min"]) * t_swmm,
    }
    n_star = compute_break_even(timing)
    lo_n, hi_n = 10, 1_000_000
    if n_star is not None and n_star > hi_n:
        n_star = None

    rnd = metrics[metrics.split == "random"]
    curve = [
        {
            "n_train": int(r["n_train"]),
            "mae": float(r["node_volume_mae_m3"]),
            "variant": r["variant"],
            "total_volume_rel_error_median": float(r["total_volume_rel_error_median"]),
            "flooded_node_f1": float(r["flooded_node_f1"]),
            "n_test": int(r["n_scenarios"]),
        }
        for _, r in rnd.sort_values(["variant", "n_train"]).iterrows()
    ]
    n_max = int(rnd["n_train"].max())
    abl = {
        v: {
            "n_train": n_max,
            "mae": float(
                rnd[(rnd.variant == v) & (rnd.n_train == n_max)]["node_volume_mae_m3"].iloc[0]
            ),
            "total_volume_rel_error_median": float(
                rnd[(rnd.variant == v) & (rnd.n_train == n_max)][
                    "total_volume_rel_error_median"
                ].iloc[0]
            ),
        }
        for v in sorted(rnd["variant"].unique())
    }
    scr = m.get("screening") or {}
    prov = m["dataset"]["provenance"]
    doc: dict[str, Any] = {
        "schema_version": GNN_SCHEMA_VERSION,
        "exp_class": m["exp_class"],
        "catchment_id": Path(cfg["catchment_dir"]).name,
        "network_version": m["network_version"],
        "model_version": m["model_version"],
        "seed": int(m["seed"]["train"]),
        "benchmark_id": m["exp_id"],
        "final_claims_source": "SWMM",
        "hardware": {**m["hardware"], "model_parameters": m.get("model_parameters")},
        "targets": targets,
        "timing": timing,
        "timing_model": {
            "variant": timing_variant,
            "n_train": int(best["n_train"]),
            "n_val": int(cfg["n_val"]),
        },
        "tested_n_range": [lo_n, hi_n],
        "break_even_n": n_star,
        "break_even_report_n": (
            int(best["break_even_n"]) if pd.notna(best["break_even_n"]) else None
        ),
        "reverification": {
            "n_sampled": int(scr.get("top_k", 0)),
            "agreement_fraction": float(scr.get("top_k_overlap", 0.0)),
            "pool_size": scr.get("pool_size"),
            "model": scr.get("model"),
            "spearman_total_volume": scr.get("spearman_total_volume"),
        },
        "learning_curve": curve,
        "ablation_no_physics": {
            "compared_at": abl,
            "seeds": 1,
            "note": "three-seed ablations in c010_gnn_ablation",
        },
        "source_git_commit": m["git_commit"],
        "source_git_dirty": m["git_dirty"],
        "training_data": {
            "experiment": prov.get("exp_id"),
            "git_commit": prov.get("git_commit"),
            "git_dirty": prov.get("git_dirty"),
        },
        "limitations": [
            "B_synthetic: two synthetic storms and provisional ranges; method test only (P11).",
            "GNN numbers never replace SWMM for counterfactual or engineering conclusions (P9).",
            "Fixed topology (connectors off): topology counterfactuals are out of scope.",
            "targets lists held-out tests only; in-distribution accuracy is in learning_curve.",
            "t_verification_s is a fixed verify_min SWMM re-runs (schema v1); the report scales "
            "verification with N, see break_even_report_n.",
            "One training seed per learning-curve point; CPU training is not bit-reproducible "
            "(about ±0.5 percentage points run to run).",
            "Timings are for one laptop (see hardware).",
        ],
    }
    if n_star is None:
        doc["break_even_note"] = NO_BREAK_EVEN_PHRASE
    return doc


def write_gnn_benchmark(exp_dir: Path, timing_variant: str = "baseline") -> Path | None:
    """Validate and write ``gnn_benchmark.json``; ``None`` if there is no held-out test."""
    exp = Path(exp_dir)
    doc = build_gnn_benchmark(exp, timing_variant)
    if not doc["targets"]:
        return None  # schema needs a held-out test; random-split-only runs (e.g. c012) skip
    problems = validate_gnn_benchmark(doc)
    if problems:
        raise ValueError(f"{doc['benchmark_id']}: invalid GNN benchmark: {problems}")
    p = exp / "gnn_benchmark.json"
    p.write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Role C: write the §6.8 GNN benchmark file.")
    ap.add_argument("--exp-dir", required=True, type=Path, nargs="+")
    ap.add_argument("--timing-variant", default="baseline")
    args = ap.parse_args(argv)
    for d in args.exp_dir:
        p = write_gnn_benchmark(d, args.timing_variant)
        msg = p if p else f"{d}: no held-out split, no gnn_benchmark.json written"
        sys.stdout.write(f"{msg}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
