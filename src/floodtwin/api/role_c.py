"""Read-only views of Role C's tracked summary tables (``reports/tables/role_c/``).

Every file is run through the result-file validators in ``floodtwin.common.result_schemas`` before it is
served; a file that fails them is refused (HTTP 502), not shown. All numbers are class B (synthetic)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from floodtwin.common.result_schemas import validate_ensemble_summary, validate_gnn_benchmark

FACTORIAL_FILE = "c005_factorial/ensemble_summary_20260101_domlur_syn_mod.json"
GNN_FILE = "c008_gnn_benchmark/gnn_benchmark.json"
BREAK_EVEN_FILE = "c008_gnn_benchmark/break_even.csv"


class InvalidResult(ValueError):
    """A tracked result file failed its validator."""


def _load(path: Path, validator: Any) -> dict[str, Any]:
    d = json.loads(path.read_text(encoding="utf-8"))
    problems = validator(d)
    if problems:
        raise InvalidResult(f"{path.name} failed validation: " + "; ".join(problems[:5]))
    if not isinstance(d, dict):
        raise InvalidResult(f"{path.name}: not a JSON object")
    return d


def interactions_view(path: Path) -> dict[str, Any]:
    """Factorial interactions and counterfactual summary (§6.7). Node lists are reduced to counts."""
    d = _load(path, validate_ensemble_summary)
    cfs = []
    for c in d.get("counterfactuals", []):
        iv = c.get("delta_flood_m3", {})
        cfs.append(
            {
                "factor": c["factor"],
                "note": c.get("modification", {}).get("note"),
                "n": c["n"],
                "delta_flood_m3_median": iv.get("median"),
                "delta_flood_m3_p05": iv.get("p05"),
                "delta_flood_m3_p95": iv.get("p95"),
                "delta_flood_m3_envelope_min": iv.get("envelope_min"),
                "delta_flood_m3_envelope_max": iv.get("envelope_max"),
                "fraction_decreased": c.get("fraction_decreased"),
                "fraction_downstream_worsened": c.get("fraction_downstream_worsened"),
                "n_downstream_worsened_nodes": len(c.get("downstream_worsened_nodes", [])),
            }
        )
    # the same ensemble's total flood volume (the baseline each delta is measured against), for percentage displays
    base = next(
        (
            o
            for o in d.get("outputs", [])
            if o.get("name") == "total_flood_volume_m3" and o.get("scope") == "total"
        ),
        None,
    )
    return {
        "event_id": d.get("event_id"),
        "ensemble_id": d.get("ensemble_id"),
        "n_scenarios": d.get("n_scenarios"),
        "baseline_total_flood_m3": (
            {"median": base.get("median"), "n": base.get("n")} if base else None
        ),
        "delta_convention": "delta_flood = baseline - counterfactual: positive means the change reduced flood volume, "
        "negative means it increased it",
        "counterfactuals": cfs,
        "interactions": d.get("interactions", []),
        "limitations": d.get("limitations", []),
    }


def gnn_view(path: Path, break_even_csv: Path | None) -> dict[str, Any]:
    """GNN benchmark (§6.8) with derived per-scenario speed-up. The GNN only screens; SWMM decides (P9, P10)."""
    d = _load(path, validate_gnn_benchmark)
    tm = d.get("timing", {})
    swmm, inf = tm.get("t_single_swmm_s"), tm.get("t_inference_s_per_scenario")
    speedup = swmm / inf if swmm and inf else None
    rows: list[dict[str, Any]] = []
    if break_even_csv is not None and break_even_csv.is_file():
        with break_even_csv.open(encoding="utf-8", newline="") as fh:
            rows = [r for r in csv.DictReader(fh) if r.get("n_train") == "1600"]
    by_variant = {
        r["variant"]: {
            "break_even_n": int(r["break_even_n"]) if r.get("break_even_n") else None,
            "total_volume_rel_error_median": float(r["total_volume_rel_error_median"]),
        }
        for r in rows
    }
    seen = [p for p in d.get("learning_curve", []) if p.get("n_train") == 1600]
    return {
        "targets": d.get("targets", []),
        "seen_storm_accuracy_at_1600": [
            {
                "variant": p["variant"],
                "total_volume_rel_error_median": p["total_volume_rel_error_median"],
            }
            for p in seen
        ],
        "timing": tm,
        "speedup_per_scenario": speedup,
        "break_even": {
            "n_constant_verification": d.get("break_even_n"),
            "n_scaled_verification": d.get("break_even_report_n"),
            "by_variant_at_n_train_1600": by_variant,
        },
        "learning_curve": d.get("learning_curve", []),
        "reverification": d.get("reverification"),
        "hardware": d.get("hardware"),
        "final_claims_source": d.get("final_claims_source"),
        "limitations": d.get("limitations", []),
    }
