"""Build the precomputed Domlur scenario library with Role B's ``run_scenario`` (unchanged).

Grid: storm depth (40, 60, 80, 100, 130, 160 mm; ``rainfall_scale = depth / 80`` on the 80 mm synthetic hyetograph)
x proposed connectors off/on x capacity action (none, restore capacity on disputed links, clear blockage on
disputed links). The baseline matches the existing vertical-slice scenarios: network_v2, midpoint parameters
(diameter 0.85 m, burial 2.0 m), seed 20261213, class B_synthetic. Parameters are midpoints, not calibrated.

The two actions reuse the existing counterfactual ``Modification`` definitions unchanged:
``capacity_factor`` x2 on "disputed" (verify_pipeline, "restore capacity") and ``blockage`` 0.0 on "disputed"
(experiments/c005_factorial, "unblock_disputed").

Usage:  python -m floodtwin.scenarios.library      # writes reports/tables/scenario_library.json (~2 min)
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from floodtwin.common import scenario_library_schema as schema
from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.contracts import Modification, ScenarioSpec, load_swmm_config, sha256_file
from floodtwin.swmm.params import load_parameter_ranges, midpoint_params
from floodtwin.swmm.rainfall import load_events_config, make_synthetic_hyetograph
from floodtwin.swmm.runner import run_scenario

log = logging.getLogger(__name__)

SEED = 20261213
BASE_EVENT_ID = "20260101_domlur_syn_mod"
BASE_DEPTH_MM = 80.0
DEPTHS_MM = (40, 60, 80, 100, 130, 160)
ACTIONS: dict[str, Modification | None] = {
    "none": None,
    "restore_capacity": Modification(
        kind="capacity_factor",
        target="disputed",
        value=2.0,
        note="Restore capacity of all DISPUTED links (2x)",
    ),
    "clear_blockage": Modification(
        kind="blockage", target="disputed", value=0.0, note="Clear blockage on the DISPUTED links"
    ),
}
REPORT = Path("reports/tables/scenario_library.json")


def scenario_id(depth_mm: int, connectors: bool, action: str) -> str:
    return f"d{depth_mm:03d}_{'conn' if connectors else 'mapped'}_{action}"


def build_library(
    out_root: Path = Path("results/scenario_library"), report_json: Path = REPORT
) -> dict[str, Any]:
    """Run the 36 scenarios and write the tracked JSON. Returns the report dict."""
    cfg = load_swmm_config()
    catchment_id = str(cfg["project"]["default_catchment"])
    cdir = Path(cfg["project"]["data_processed_dir"]) / catchment_id
    net_path = cdir / "network_v2.gpkg"
    network = load_network_gpkg(net_path)
    val = cdir / "network_v2_validation.json"
    net_hash = (
        str(json.loads(val.read_text(encoding="utf-8"))["network_version"])
        if val.exists()
        else sha256_file(net_path)[:16]
    )
    ev = load_events_config()[BASE_EVENT_ID]
    rain = make_synthetic_hyetograph(
        ev.event_id, ev.start_utc, ev.end_utc, BASE_DEPTH_MM, ev.interval_min
    )

    mid = midpoint_params(load_parameter_ranges())
    mid["conduit_diameter_m"] = 0.85
    mid["burial_depth_m"] = 2.0
    base_scale = float(mid.get("rainfall_scale", 1.0))

    scenarios: list[dict[str, Any]] = []
    for depth in DEPTHS_MM:
        for connectors in (False, True):
            for action, mod in ACTIONS.items():
                sid = scenario_id(depth, connectors, action)
                params = dict(mid)
                params["rainfall_scale"] = base_scale * depth / BASE_DEPTH_MM
                spec = ScenarioSpec(
                    scenario_id=f"explorer_{sid}",
                    exp_class="B_synthetic",
                    catchment_id=catchment_id,
                    event_id=BASE_EVENT_ID,
                    network_version=net_hash,
                    model_version="role_b_v1",
                    params=params,
                    modifications=[mod] if mod else [],
                    seed=SEED,
                )
                res = run_scenario(
                    spec,
                    Path(out_root) / sid,
                    network=network,
                    rainfall_df=rain,
                    use_connectors=connectors,
                    apply_evidence_status=True,
                )
                df = pd.read_parquet(res.node_summary_path)
                vols = {str(r.node_id): round(float(r.flood_volume_m3), 1) for r in df.itertuples()}
                scenarios.append(
                    {
                        "scenario_id": sid,
                        "depth_mm": depth,
                        "connectors": connectors,
                        "capacity_action": action,
                        "rainfall_scale": round(params["rainfall_scale"], 6),
                        "run_id": res.run_id,
                        "status": res.status,
                        "total_flood_volume_m3": round(float(df["flood_volume_m3"].sum()), 1),
                        "flooded_node_count": int((df["flood_volume_m3"] > 0).sum()),
                        "n_nodes": int(len(df)),
                        "max_depth_m": (
                            round(float(df["max_depth_m"].max()), 2)
                            if "max_depth_m" in df
                            else None
                        ),
                        "continuity_errors": {k: v for k, v in res.continuity_errors.items()},
                        "node_flood_volume_m3": vols,
                    }
                )
                log.info(
                    "%s: %.0f m3, %d nodes",
                    sid,
                    scenarios[-1]["total_flood_volume_m3"],
                    scenarios[-1]["flooded_node_count"],
                )

    report: dict[str, Any] = {
        "schema": schema.SCHEMA,
        "exp_class": "B_synthetic",
        "catchment_id": catchment_id,
        "network_version": net_hash,
        "model_version": "role_b_v1",
        "seed": SEED,
        "base_event_id": BASE_EVENT_ID,
        "base_depth_mm": BASE_DEPTH_MM,
        "parameters_note": (
            "Parameters are range midpoints (configs/params/ranges.yaml; conduit diameter 0.85 m, burial 2.0 m), "
            "not calibrated, and the same as the existing baseline scenarios. rainfall_scale = depth / 80."
        ),
        "caveats": [
            "Synthetic experiment (class B): a design storm scaled from one 80 mm hyetograph, run through the model; "
            "not validation and not evidence of predictive performance.",
            "Node flooding volumes are SWMM outputs, not a flood map.",
            "Parameters are midpoints, not calibrated; the proposed connectors are inferred, not mapped drains.",
            "A single parameter set and seed: no uncertainty is shown, so differences between scenarios are not uncertainty results.",
        ],
        "axes": {
            "depth_mm": list(DEPTHS_MM),
            "connectors": [False, True],
            "capacity_action": list(ACTIONS),
        },
        "actions": {
            k: (
                {"kind": m.kind, "target": m.target, "value": m.value, "note": m.note}
                if m
                else {"note": "no capacity action"}
            )
            for k, m in ACTIONS.items()
        },
        "baseline_id": scenario_id(80, False, "none"),
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scenarios": scenarios,
    }
    problems = schema.check(report)
    if problems:
        raise ValueError(f"scenario library failed validation: {problems[:5]}")
    Path(report_json).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    build_library()
