"""End-to-end Class B_synthetic verification of Role B on Role A's domlur_a25_b13 network_v2.

Runs:
1. Network -> SWMM .inp build (mapped_only and with_all_connectors) + ID QA against network_v2.
2. SWMM simulation + continuity error check (< 5%) + volume-fill surface spreading on 30 m DEM.
3. Seeded P8 fair-comparison calibration + frozen ensemble + held-out evaluation + identifiability
   on synthetic twin targets (strictly tagged ``B_synthetic``, NEVER claimed as Class C validation).
4. Single-factor counterfactuals directly in SWMM across the accepted ensemble, including
   downstream-node non-monotonicity checks.

Writes ``reports/tables/b_synthetic_verification.json``.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import pandas as pd

from floodtwin.calib.protocol import run_fair_comparison
from floodtwin.cf.engine import run_counterfactual, run_counterfactual_ensemble
from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.contracts import Modification, ScenarioSpec, load_swmm_config, sha256_file
from floodtwin.swmm.params import load_parameter_ranges, midpoint_params
from floodtwin.swmm.rainfall import load_events_config, make_synthetic_hyetograph
from floodtwin.swmm.runner import run_scenario

log = logging.getLogger(__name__)

_SECTION_RE = re.compile(r"^\s*\[([A-Z_]+)\]\s*$")


def _check_inp_ids_against_network(inp_path: Path, network) -> dict[str, Any]:
    """Self-contained graph QA matching ``floodtwin.geo.deliverables.graph_qa`` without importing geo."""
    node_secs = {"JUNCTIONS", "OUTFALLS", "STORAGE", "DIVIDERS"}
    link_secs = {"CONDUITS", "PUMPS", "ORIFICES", "WEIRS", "OUTLETS"}
    ids: dict[str, set[str]] = {"nodes": set(), "links": set()}
    sec = None
    for line in Path(inp_path).read_text(encoding="utf-8").splitlines():
        m = _SECTION_RE.match(line)
        if m:
            sec = m.group(1)
            continue
        s = line.split(";", 1)[0].strip()
        if not s or sec is None:
            continue
        if sec in node_secs:
            ids["nodes"].add(s.split()[0])
        elif sec in link_secs:
            ids["links"].add(s.split()[0])

    want_n = set(network.nodes["node_id"].astype(str))
    want_l = set(network.links["link_id"].astype(str))
    conns = set(network.inferred_connections["conn_id"].astype(str)) if len(network.inferred_connections) else set()
    used_conns = conns & ids["links"]
    return {
        "nodes_missing_in_inp": sorted(want_n - ids["nodes"]),
        "nodes_extra_in_inp": sorted(ids["nodes"] - want_n),
        "links_missing_in_inp": sorted(want_l - ids["links"]),
        "links_extra_in_inp": sorted(ids["links"] - want_l - used_conns),
        "connectors_used": sorted(used_conns),
        "match": not (
            (want_n ^ ids["nodes"])
            or (want_l - ids["links"])
            or (ids["links"] - want_l - used_conns)
        ),
    }


def run_verification(
    out_root: Path = Path("results/b_synthetic_verification"),
    report_json: Path = Path("reports/tables/b_synthetic_verification.json"),
    budget_n: int = 12,
    seed: int = 20261213,
) -> dict[str, Any]:
    """Execute the full Class B_synthetic Role B verification suite on ``domlur_a25_b13``."""
    cfg = load_swmm_config()
    catchment_id = str(cfg["project"]["default_catchment"])
    catchment_dir = Path(cfg["project"]["data_processed_dir"]) / catchment_id
    net_path = catchment_dir / "network_v2.gpkg"
    dem_path = catchment_dir / "terrain" / "dem_conditioned.tif"
    mask_path = catchment_dir / "terrain" / "catchment_mask.tif"

    network = load_network_gpkg(net_path)
    val_json = catchment_dir / "network_v2_validation.json"
    if val_json.exists():
        net_hash = str(json.loads(val_json.read_text(encoding="utf-8"))["network_version"])
    else:
        net_hash = sha256_file(net_path)[:16]
    net_file_sha256 = sha256_file(net_path)
    ranges = load_parameter_ranges()
    events = load_events_config()

    ev_cal = events["20260101_domlur_syn_mod"]
    ev_ho = events["20260102_domlur_syn_ext"]
    rain_cal = make_synthetic_hyetograph(
        ev_cal.event_id, ev_cal.start_utc, ev_cal.end_utc, ev_cal.total_rain_mm or 80.0, ev_cal.interval_min
    )
    rain_ho = make_synthetic_hyetograph(
        ev_ho.event_id, ev_ho.start_utc, ev_ho.end_utc, ev_ho.total_rain_mm or 130.0, ev_ho.interval_min
    )

    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    # 1. Vertical-slice runs (mapped_only and with_all_connectors) + surface spreading
    mid = midpoint_params(ranges)
    mid["conduit_diameter_m"] = 0.85
    mid["burial_depth_m"] = 2.0

    spec_mapped = ScenarioSpec(
        scenario_id="domlur_syn_mapped",
        exp_class="B_synthetic",
        catchment_id=catchment_id,
        event_id=ev_cal.event_id,
        network_version=net_hash,
        model_version="role_b_v1",
        params=mid,
        modifications=[],
        seed=seed,
    )
    res_mapped = run_scenario(
        spec_mapped,
        out_root / "slice_mapped",
        network=network,
        dem_path=dem_path,
        mask_path=mask_path,
        rainfall_df=rain_cal,
        use_connectors=False,
        apply_evidence_status=True,
        run_surface_spreading=True,
    )
    qa_mapped = _check_inp_ids_against_network(res_mapped.inp_path, network)
    man_mapped = json.loads(res_mapped.manifest_path.read_text(encoding="utf-8"))

    res_conn = run_scenario(
        spec_mapped,
        out_root / "slice_connected",
        network=network,
        dem_path=dem_path,
        mask_path=mask_path,
        rainfall_df=rain_cal,
        use_connectors=True,
        apply_evidence_status=True,
        run_surface_spreading=True,
    )
    qa_conn = _check_inp_ids_against_network(res_conn.inp_path, network)
    man_conn = json.loads(res_conn.manifest_path.read_text(encoding="utf-8"))

    # 2. Synthetic twin truth (reconciled, with connectors) for Class B fair-comparison harness test
    truth_params = dict(mid)
    truth_params["conduit_diameter_m"] = 0.75
    truth_params["status_capacity_factor"] = 0.45
    truth_params["imperviousness"] = 0.78
    truth_params["rainfall_scale"] = 1.05

    truth_cal_spec = ScenarioSpec(
        scenario_id="syn_truth_cal",
        exp_class="B_synthetic",
        catchment_id=catchment_id,
        event_id=ev_cal.event_id,
        network_version=net_hash,
        model_version="role_b_v1",
        params=truth_params,
        modifications=[],
        seed=seed + 1,
    )
    truth_cal_res = run_scenario(
        truth_cal_spec,
        out_root / "syn_truth_cal",
        network=network,
        dem_path=dem_path,
        mask_path=mask_path,
        rainfall_df=rain_cal,
        use_connectors=True,
        apply_evidence_status=True,
    )
    truth_cal_df = pd.read_parquet(truth_cal_res.node_summary_path)

    truth_ho_spec = ScenarioSpec(
        scenario_id="syn_truth_ho",
        exp_class="B_synthetic",
        catchment_id=catchment_id,
        event_id=ev_ho.event_id,
        network_version=net_hash,
        model_version="role_b_v1",
        params=truth_params,
        modifications=[],
        seed=seed + 2,
    )
    truth_ho_res = run_scenario(
        truth_ho_spec,
        out_root / "syn_truth_ho",
        network=network,
        dem_path=dem_path,
        mask_path=mask_path,
        rainfall_df=rain_ho,
        use_connectors=True,
        apply_evidence_status=True,
    )
    truth_ho_df = pd.read_parquet(truth_ho_res.node_summary_path)

    varied_params = [
        "conduit_diameter_m",
        "conduit_manning_n",
        "imperviousness",
        "rainfall_scale",
        "status_capacity_factor",
        "infiltration_green_ampt_conductivity_mm_per_hr",
    ]
    fair = run_fair_comparison(
        exp_class="B_synthetic",
        network=network,
        network_version=net_hash,
        model_version="role_b_v1",
        ranges=ranges,
        calibration_events=[(ev_cal, rain_cal, truth_cal_df)],
        heldout_events=[(ev_ho, rain_ho, truth_ho_df)],
        out_dir=out_root / "fair_comparison",
        budget_n=budget_n,
        seed=seed,
        param_names=varied_params,
        reconciled_use_connectors=True,
        dem_path=dem_path,
        mask_path=mask_path,
    )

    # 3. Single-factor counterfactuals across accepted reconciled ensemble
    accepted_specs = [
        ScenarioSpec(
            scenario_id=f"cf_base_{i:02d}",
            exp_class="B_synthetic",
            catchment_id=catchment_id,
            event_id=ev_ho.event_id,
            network_version=net_hash,
            model_version="role_b_v1",
            params=p,
            modifications=[],
            seed=seed + 100 + i,
        )
        for i, p in enumerate(fair.reconciled_calibration.frozen_ensemble.accepted_params)
    ]

    disputed_links = network.links[network.links["evidence_status"] == "DISPUTED"].sort_values("link_id")
    sample_disputed_link = str(disputed_links["link_id"].iloc[0])

    cf_restore_disputed = run_counterfactual_ensemble(
        baseline_specs=accepted_specs,
        modification=Modification(
            kind="capacity_factor",
            target="disputed",
            value=2.0,
            note="Restore capacity of all DISPUTED links (2x)",
        ),
        network=network,
        out_dir=out_root / "cf_restore_disputed",
        rainfall_df=rain_ho,
        dem_path=dem_path,
        mask_path=mask_path,
        use_connectors=True,
        apply_evidence_status=True,
    )

    cf_single_link = run_counterfactual(
        baseline_spec=accepted_specs[0],
        modification=Modification(
            kind="capacity_factor",
            target=sample_disputed_link,
            value=2.0,
            note=f"Restore capacity on single disputed link {sample_disputed_link}",
        ),
        network=network,
        out_dir=out_root / "cf_single_link",
        rainfall_df=rain_ho,
        dem_path=dem_path,
        mask_path=mask_path,
        use_connectors=True,
        apply_evidence_status=True,
    )

    cf_rainfall_norm = run_counterfactual_ensemble(
        baseline_specs=accepted_specs,
        modification=Modification(
            kind="rainfall_scale",
            target="global",
            value=0.75,
            note="Reduce storm rainfall intensity by 25%",
        ),
        network=network,
        out_dir=out_root / "cf_rainfall_norm",
        rainfall_df=rain_ho,
        dem_path=dem_path,
        mask_path=mask_path,
        use_connectors=True,
        apply_evidence_status=True,
    )

    # 4. Generate diagnostic figures (with mandatory §7.9 captions: exp_class, event, n_scenarios, caveat)
    fig_dir = Path("reports/figures")
    fig_dir.mkdir(parents=True, exist_ok=True)
    _plot_inundation_figure(
        res_conn.inundation_path,
        network,
        fig_dir / "b_01_domlur_synthetic_inundation.png",
    )
    _plot_tradeoff_figure(
        fair.reconciled_calibration.all_runs_table,
        fig_dir / "b_02_parameter_tradeoff_synthetic.png",
        budget_n=budget_n,
    )

    summary: dict[str, Any] = {
        "exp_class": "B_synthetic",
        "caveat": "Synthetic verification on domlur_a25_b13 network_v2; NOT Class C historical validation (Gate 1 not met).",
        "catchment_id": catchment_id,
        "network_version": net_hash,
        "network_gpkg_file_sha256": net_file_sha256,
        "seed": seed,
        "budget_n": budget_n,
        "vertical_slice": {
            "mapped_only": {
                "status": res_mapped.status,
                "runtime_s": round(res_mapped.runtime_s, 3),
                "model_hash": res_mapped.model_hash,
                "continuity_errors": res_mapped.continuity_errors,
                "graph_qa": qa_mapped,
                "total_flood_volume_m3": man_mapped["total_flood_volume_m3"],
                "flooded_node_count": man_mapped["flooded_node_count"],
                "surface_spreading": man_mapped["surface_spreading"],
            },
            "with_all_connectors": {
                "status": res_conn.status,
                "runtime_s": round(res_conn.runtime_s, 3),
                "model_hash": res_conn.model_hash,
                "continuity_errors": res_conn.continuity_errors,
                "graph_qa": qa_conn,
                "total_flood_volume_m3": man_conn["total_flood_volume_m3"],
                "flooded_node_count": man_conn["flooded_node_count"],
                "surface_spreading": man_conn["surface_spreading"],
            },
        },
        "fair_comparison_synthetic": {
            "official_heldout_summary": fair.official_heldout["events"][ev_ho.event_id]["summary"],
            "reconciled_heldout_summary": fair.reconciled_heldout["events"][ev_ho.event_id]["summary"],
            "reconciled_identifiability": [
                r.to_dict() for r in fair.reconciled_calibration.identifiability
            ],
        },
        "counterfactuals_synthetic": {
            "restore_all_disputed_2x": cf_restore_disputed.to_dict(),
            "restore_single_disputed_link": cf_single_link.to_summary_dict(),
            "reduce_rainfall_25pct": cf_rainfall_norm.to_dict(),
        },
    }

    report_json = Path(report_json)
    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return summary


def _plot_inundation_figure(inundation_tif: Path | None, network, out_png: Path) -> None:
    if inundation_tif is None or not Path(inundation_tif).exists():
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import rasterio

    with rasterio.open(inundation_tif) as src:
        arr = src.read(1).astype(float)
        if src.nodata is not None:
            arr[arr == src.nodata] = np.nan
        arr[arr <= 0.01] = np.nan
        bounds = src.bounds

    fig, ax = plt.subplots(figsize=(7.5, 6.0), dpi=150)
    network.catchment.boundary.plot(ax=ax, color="#333333", linewidth=1.2, label="Catchment boundary")
    network.links.plot(ax=ax, color="#555555", linewidth=0.8, alpha=0.8, label="Mapped drains")
    im = ax.imshow(
        arr,
        extent=[bounds.left, bounds.right, bounds.bottom, bounds.top],
        cmap="Blues",
        vmin=0.0,
        vmax=float(np.nanpercentile(arr, 98)) if np.any(np.isfinite(arr)) else 1.0,
        alpha=0.85,
        zorder=3,
    )
    cbar = fig.colorbar(im, ax=ax, shrink=0.75)
    cbar.set_label("Simulated max depth (m)")
    ax.set_title("domlur_a25_b13 — Surface-Spread Inundation (B_synthetic, n=1)")
    ax.set_xlabel("Easting (m, EPSG:32643)")
    ax.set_ylabel("Northing (m, EPSG:32643)")
    fig.text(
        0.5,
        0.01,
        "Class B_synthetic | Event: 20260101_domlur_syn_mod (80 mm) | n=1 | "
        "30 m DSM quasi-static volume-fill; cannot resolve street-scale flooding (§5.4).",
        ha="center",
        fontsize=7.5,
        color="#444444",
    )
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(out_png)
    plt.close(fig)


def _plot_tradeoff_figure(all_runs_df: pd.DataFrame, out_png: Path, budget_n: int) -> None:
    if "conduit_diameter_m" not in all_runs_df.columns or "rainfall_scale" not in all_runs_df.columns:
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6.5, 4.8), dpi=150)
    acc = all_runs_df["accepted"].astype(bool)
    sc = ax.scatter(
        all_runs_df.loc[~acc, "conduit_diameter_m"],
        all_runs_df.loc[~acc, "rainfall_scale"],
        c=all_runs_df.loc[~acc, "objective"],
        cmap="viridis_r",
        s=55,
        alpha=0.75,
        label="Rejected LHS samples",
    )
    ax.scatter(
        all_runs_df.loc[acc, "conduit_diameter_m"],
        all_runs_df.loc[acc, "rainfall_scale"],
        facecolors="none",
        edgecolors="#d62728",
        linewidths=2.0,
        s=110,
        label=f"Accepted ensemble (n={int(acc.sum())})",
    )
    cbar = fig.colorbar(sc, ax=ax)
    cbar.set_label("Calibration objective (lower is better)")
    ax.set_xlabel("conduit_diameter_m (m, ASSUMED)")
    ax.set_ylabel("rainfall_scale (fraction, ASSUMED)")
    ax.set_title("Parameter Trade-Off: Diameter vs. Rainfall Scale (B_synthetic)")
    ax.legend(loc="best", fontsize=8)
    fig.text(
        0.5,
        0.01,
        f"Class B_synthetic | domlur_a25_b13 | N_cal={budget_n}, n_accepted={int(acc.sum())} | "
        "Synthetic twin calibration only; not Class C validation (P11).",
        ha="center",
        fontsize=7.5,
        color="#444444",
    )
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(out_png)
    plt.close(fig)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    out = run_verification()
    log.info("Role B synthetic verification complete. Summary written to reports/tables/b_synthetic_verification.json")
