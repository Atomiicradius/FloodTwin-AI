"""Class B integration tests verifying Role B against Role A's domlur_a25_b13 network_v2."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from floodtwin.geo.deliverables import graph_qa
from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.contracts import ScenarioSpec
from floodtwin.swmm.params import load_parameter_ranges, midpoint_params
from floodtwin.swmm.runner import run_scenario

NET_V2 = Path("data/processed/domlur_a25_b13/network_v2.gpkg")
DEM_V2 = Path("data/processed/domlur_a25_b13/terrain/dem_conditioned.tif")
MASK_V2 = Path("data/processed/domlur_a25_b13/terrain/catchment_mask.tif")


@pytest.mark.skipif(not NET_V2.exists(), reason="network_v2.gpkg not generated locally")
def test_domlur_network_v2_swmm_graph_qa_and_spreading(tmp_path: Path) -> None:
    """Verify domlur_a25_b13 builds, passes Role A graph_qa, meets continuity < 5%, and spreads."""
    net = load_network_gpkg(NET_V2)
    ranges = load_parameter_ranges()
    params = midpoint_params(ranges)
    params["conduit_diameter_m"] = 0.85

    spec = ScenarioSpec(
        scenario_id="domlur_int_test",
        exp_class="B_synthetic",
        catchment_id="domlur_a25_b13",
        event_id="20260101_domlur_syn_mod",
        network_version="686ff654f522c87f",
        model_version="role_b_v1",
        params=params,
        modifications=[],
        seed=42,
    )

    # 1. With connectors: exact 1-to-1 match with Role A's graph_qa (69 nodes, 62 links + 5 conns)
    res_conn = run_scenario(
        spec,
        tmp_path / "conn",
        network=net,
        dem_path=DEM_V2,
        mask_path=MASK_V2,
        use_connectors=True,
        run_surface_spreading=True,
    )
    qa = graph_qa(res_conn.inp_path, net.nodes, net.links, net.inferred_connections)
    assert qa["match"] is True
    assert len(qa["connectors_used"]) == 5
    assert abs(res_conn.continuity_errors["runoff_pct"]) < 5.0
    assert abs(res_conn.continuity_errors["flow_routing_pct"]) < 5.0
    assert res_conn.inundation_path is not None and res_conn.inundation_path.exists()
    assert (tmp_path / "conn" / "extent_mask.tif").exists()
    assert (tmp_path / "conn" / "per_node_spread_summary.parquet").exists()

    # 2. Mapped only: virtual outfall handles N785411_1438075 (in_deg=3) cleanly
    res_map = run_scenario(
        spec,
        tmp_path / "mapped",
        network=net,
        dem_path=DEM_V2,
        mask_path=MASK_V2,
        use_connectors=False,
        run_surface_spreading=False,
    )
    assert abs(res_map.continuity_errors["runoff_pct"]) < 5.0
    assert abs(res_map.continuity_errors["flow_routing_pct"]) < 5.0
    df_map = pd.read_parquet(res_map.node_summary_path)
    assert len(df_map) == len(net.nodes)
