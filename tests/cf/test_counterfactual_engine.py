"""Class A unit tests for Role B single-factor counterfactual engine (technical-specs.md §5.8)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from floodtwin.cf.engine import downstream_nodes_of, run_counterfactual, run_counterfactual_ensemble
from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.contracts import Modification, ScenarioSpec
from floodtwin.swmm.params import load_parameter_ranges, midpoint_params
from floodtwin.swmm.rainfall import make_synthetic_hyetograph
from tests.swmm.test_swmm_builder_runner import _make_toy_network_gpkg


def test_reducing_conduit_capacity_increases_flooding(tmp_path: Path) -> None:
    """Mandatory Class A test (§7.3): reducing capacity changes ΔFlood in expected direction."""
    gpkg = _make_toy_network_gpkg(tmp_path)
    net = load_network_gpkg(gpkg)

    # Verify downstream node resolution
    ds = downstream_nodes_of(net, "L1")
    assert "N3" in ds

    ranges = load_parameter_ranges(Path("configs/params/ranges.yaml"))
    params = midpoint_params(ranges)
    params["conduit_diameter_m"] = 0.60
    params["burial_depth_m"] = 1.5
    params["status_capacity_factor"] = 1.0

    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc)
    rain_df = make_synthetic_hyetograph("20260101_cf", start, end, total_rain_mm=100.0, interval_min=15)

    base_spec = ScenarioSpec(
        scenario_id="cf_base",
        exp_class="A_unit",
        catchment_id="toy",
        event_id="20260101_cf",
        network_version="toy_v2",
        model_version="b_v1",
        params=params,
        modifications=[],
        seed=7,
    )

    # Halve capacity of L1 -> flooding must increase (ΔFlood = base - cf < 0)
    mod_reduce = Modification(
        kind="capacity_factor",
        target="L1",
        value=0.25,
        note="Reduce L1 capacity to 25% of baseline",
    )
    res_reduce = run_counterfactual(
        baseline_spec=base_spec,
        modification=mod_reduce,
        network=net,
        out_dir=tmp_path / "cf_reduce",
        rainfall_df=rain_df,
        use_connectors=False,
    )
    assert res_reduce.counterfactual_total_flood_m3 > res_reduce.baseline_total_flood_m3
    assert res_reduce.delta_total_flood_m3 < 0.0

    # Doubling capacity of global network -> flooding must decrease (ΔFlood = base - cf > 0)
    mod_restore = Modification(
        kind="capacity_factor",
        target="global",
        value=4.0,
        note="Restore/increase capacity across all links",
    )
    res_restore = run_counterfactual(
        baseline_spec=base_spec,
        modification=mod_restore,
        network=net,
        out_dir=tmp_path / "cf_restore",
        rainfall_df=rain_df,
        use_connectors=False,
    )
    assert res_restore.counterfactual_total_flood_m3 < res_restore.baseline_total_flood_m3
    assert res_restore.delta_total_flood_m3 > 0.0

    # Ensemble counterfactual across 2 specs
    ens = run_counterfactual_ensemble(
        baseline_specs=[base_spec, base_spec],
        modification=Modification(kind="capacity_factor", target="disputed", value=2.0),
        network=net,
        out_dir=tmp_path / "cf_ens",
        rainfall_df=rain_df,
        use_connectors=False,
    )
    assert ens.n_scenarios == 2
    assert (tmp_path / "cf_ens" / "counterfactual_ensemble_summary.json").exists()
