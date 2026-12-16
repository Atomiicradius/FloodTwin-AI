"""Write ``ensemble_summary_<event>.json`` (data-and-contracts.md §6.7, D-008) for the API/dashboard.

    PYTHONPATH=src python -m floodtwin.uncertainty.result_files --exp-dir results/c002_envelope

Works on finished ``envelope`` and ``factorial`` experiments from their tables (``nodes.parquet``,
``scenario_totals.csv``, ``run_specs.csv``, manifest) and validates every file with Role D's
``floodtwin.common.result_schemas.validate_ensemble_summary`` before writing it.

Choices the schema leaves open (stated in each file's ``limitations``):

- ``p05``/``p95`` are the 5th/95th percentiles over ensemble members (a scenario envelope, P13).
- For a factorial, ``outputs`` describe the baseline members (all factors off), and
  ``interactions`` use the **mean** over members, because only means satisfy
  ``interaction = combined − Σ individual`` exactly. Medians are in ``factorial_effects_summary.csv``.
- ``downstream_worsened_nodes`` lists every node (other than the factor's own target set) whose
  flood volume rose by more than the flood threshold in at least one member. The node network
  has no single "downstream" direction for global factors, so all nodes are checked.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from floodtwin.common.result_schemas import ENSEMBLE_SCHEMA_VERSION, validate_ensemble_summary
from floodtwin.uncertainty.interactions import Factor, factorial_effects, node_effects

LIMITATIONS_COMMON = [
    "B_synthetic: synthetic design storms and Role B's provisional ranges.yaml v1; tests the "
    "method only and supports no claim about real flooding (P11).",
    "Node flood volume is water leaving the SWMM network (ponding off); it is not a flood map "
    "(P5).",
    "p05/p95 are percentiles over ensemble members: a scenario envelope, not guaranteed "
    "limits (P13).",
    "Parameters are sampled independently; correlations between parameters are not modelled.",
]


def _interval(values: np.ndarray, lo: float, hi: float) -> dict[str, float]:
    v = np.asarray(values, dtype=float)
    return {
        "median": float(np.median(v)),
        "p05": float(np.quantile(v, lo)),
        "p95": float(np.quantile(v, hi)),
        "envelope_min": float(v.min()),
        "envelope_max": float(v.max()),
    }


def _header(
    manifest: dict[str, Any], ensemble_id: str, event_id: str, n: int, lo: float, hi: float
) -> dict[str, Any]:
    return {
        "schema_version": ENSEMBLE_SCHEMA_VERSION,
        "exp_class": manifest["exp_class"],
        "catchment_id": manifest["config"]["generator"]["catchment_id"],
        "network_version": manifest["network_version"],
        "model_version": manifest["model_version"],
        "seed": int(manifest["seed"]),
        "ensemble_id": ensemble_id,
        "event_id": event_id,
        "n_scenarios": int(n),
        "interval_pct": [round(lo * 100), round(hi * 100)],
        "source_experiment": manifest["exp_id"],
        "source_git_commit": manifest["git_commit"],
        "source_git_dirty": manifest["git_dirty"],
    }


def _outputs(
    nodes: pd.DataFrame, totals: pd.DataFrame, threshold: float, lo: float, hi: float
) -> list[dict[str, Any]]:
    n = len(totals)
    out = [
        {
            "name": "total_flood_volume_m3",
            "unit": "m3",
            "scope": "total",
            "n": n,
            **_interval(totals["total_flood_volume_m3"], lo, hi),
        },
        {
            "name": "flooded_nodes",
            "unit": "count",
            "scope": "total",
            "n": n,
            **_interval(totals["flooded_nodes"], lo, hi),
        },
    ]
    for node_id, g in nodes.groupby("node_id", sort=True):
        v = g["flood_volume_m3"].to_numpy(float)
        out.append(
            {
                "name": "flood_volume_m3",
                "unit": "m3",
                "scope": "node",
                "node_id": node_id,
                "n": int(len(v)),
                **_interval(v, lo, hi),
                "fraction_flooded": float((v > threshold).mean()),
            }
        )
    return out


def envelope_summaries(
    exp: Path, manifest: dict[str, Any], settings: dict[str, Any]
) -> list[dict[str, Any]]:
    """One summary per event of an ``envelope`` experiment."""
    env = settings["envelope"]
    lo, hi, thr = env["lower_quantile"], env["upper_quantile"], env["flood_volume_threshold_m3"]
    nodes = pd.read_parquet(exp / "nodes.parquet")
    totals = pd.read_csv(exp / "scenario_totals.csv")
    docs = []
    for ev, t in totals.groupby("event_id", sort=True):
        doc = _header(manifest, f"{manifest['exp_id']}_{ev}", ev, len(t), lo, hi)
        doc["outputs"] = _outputs(nodes[nodes.event_id == ev], t, thr, lo, hi)
        doc["limitations"] = LIMITATIONS_COMMON + [
            f"{len(t)} members; percentiles from small ensembles are themselves uncertain."
        ]
        docs.append(doc)
    return docs


def _modification(f: Factor) -> dict[str, Any]:
    if f.normalize_param:
        return {
            "kind": f.kind,
            "target": f.target,
            "value": None,
            "normalize_param": f.normalize_param,
            "normalize_to": f.normalize_to,
            "note": f"multiplier varies by member: brings {f.normalize_param} to "
            f"{f.normalize_to}. {f.note}".strip(),
        }
    return {"kind": f.kind, "target": f.target, "value": f.value, "note": f.note}


def factorial_summaries(
    exp: Path, manifest: dict[str, Any], settings: dict[str, Any]
) -> list[dict[str, Any]]:
    """One summary per event of a ``factorial`` experiment (baseline, counterfactuals, interactions)."""
    env = settings["envelope"]
    lo, hi, thr = env["lower_quantile"], env["upper_quantile"], env["flood_volume_threshold_m3"]
    factors = [Factor.from_dict(f) for f in manifest["config"]["analysis"]["factors"]]
    k = len(factors)
    nodes = pd.read_parquet(exp / "nodes.parquet")
    totals = pd.read_csv(exp / "scenario_totals.csv")
    base_tag = "_f" + "0" * k
    eff = factorial_effects(totals, factors, "total_flood_volume_m3")
    node_eff = node_effects(nodes, factors)
    docs = []
    for ev, t in totals.groupby("event_id", sort=True):
        base_t = t[t["scenario_id"].str.endswith(base_tag)]
        base_ids = set(base_t["scenario_id"])
        doc = _header(manifest, f"{manifest['exp_id']}_{ev}", ev, len(base_t), lo, hi)
        doc["outputs"] = _outputs(nodes[nodes.scenario_id.isin(base_ids)], base_t, thr, lo, hi)
        e = eff[eff.event_id == ev]
        ne = node_eff[node_eff.event_id == ev]
        cfs = []
        for f in factors:
            d = e[(e.effect_type == "individual") & (e.effect == f.name)]["delta"].to_numpy(float)
            worse = ne[(ne.effect == f.name) & (ne.delta < -thr)]
            per_member = worse.groupby("base_id").size()
            cfs.append(
                {
                    "factor": f.name,
                    "modification": _modification(f),
                    "n": int(len(d)),
                    "delta_flood_m3": _interval(d, lo, hi),
                    "fraction_decreased": float((d > 0).mean()),
                    "fraction_downstream_worsened": float(len(per_member) / max(len(d), 1)),
                    "downstream_worsened_nodes": sorted(worse["node_id"].unique().tolist()),
                }
            )
        doc["counterfactuals"] = cfs
        ind = {
            f.name: float(e[(e.effect_type == "individual") & (e.effect == f.name)]["delta"].mean())
            for f in factors
        }
        comb = float(e[e.effect_type == "combined"]["delta"].mean())
        doc["interactions"] = [
            {
                "factors": [f.name for f in factors],
                "design": "full_factorial" if k <= 6 else "shapley_permutation",
                "statistic": "mean over members",
                "individual_effects_m3": ind,
                "combined_effect_m3": comb,
                "interaction_effect_m3": comb - sum(ind.values()),
            }
        ]
        doc["limitations"] = LIMITATIONS_COMMON + [
            f"{len(base_t)} members only; the factor set is provisional and still to be agreed "
            "with Role B.",
            "interactions use means over members (so combined = Σ individual + interaction holds "
            "exactly); medians are in factorial_effects_summary.csv.",
            "downstream_worsened_nodes: every node whose flood volume rose by more than "
            f"{thr} m3 in at least one member.",
        ]
        docs.append(doc)
    return docs


BUILDERS = {"envelope": envelope_summaries, "factorial": factorial_summaries}


def write_ensemble_summaries(exp_dir: Path, settings: dict[str, Any]) -> list[Path]:
    """Validate and write the summaries of one experiment; ``[]`` for other analysis types."""
    exp = Path(exp_dir)
    manifest = json.loads((exp / "experiment_manifest.json").read_text(encoding="utf-8"))
    kind = manifest["config"]["analysis"]["type"]
    if kind not in BUILDERS:
        return []
    paths = []
    for doc in BUILDERS[kind](exp, manifest, settings):
        problems = validate_ensemble_summary(doc)
        if problems:
            raise ValueError(f"{doc['ensemble_id']}: invalid ensemble summary: {problems}")
        p = exp / f"ensemble_summary_{doc['event_id']}.json"
        p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        paths.append(p)
    return paths


def main(argv: Sequence[str] | None = None) -> int:
    from floodtwin.uncertainty.experiment import load_settings

    ap = argparse.ArgumentParser(description="Role C: write §6.7 ensemble summaries.")
    ap.add_argument("--exp-dir", required=True, type=Path, nargs="+")
    ap.add_argument("--settings", type=Path, default=Path("configs/uncertainty.yaml"))
    args = ap.parse_args(argv)
    settings = load_settings(args.settings)
    for d in args.exp_dir:
        for p in write_ensemble_summaries(d, settings):
            sys.stdout.write(f"{p}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
