"""Class B integration check: generated specs are accepted and run by Role B's runner.

Skipped when Role A's network_v2.gpkg has not been generated locally (it is not committed).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.params import load_parameter_ranges
from floodtwin.swmm.rainfall import load_events_config
from floodtwin.swmm.runner import run_scenario
from floodtwin.uncertainty import GeneratorConfig, generate_scenarios

NET_V2 = Path("data/processed/domlur_a25_b13/network_v2.gpkg")


@pytest.mark.skipif(not NET_V2.exists(), reason="network_v2.gpkg not generated locally")
def test_generated_specs_run_through_run_scenario(tmp_path: Path) -> None:
    cfg = GeneratorConfig(
        exp_id="c_int", exp_class="B_synthetic", catchment_id="domlur_a25_b13",
        event_ids=("20260101_domlur_syn_mod",), method="lhs", n_samples=2, seed=2026,
        model_version="role_b_v1", network_path=NET_V2,
        vary=("rainfall_scale", "blockage_fraction", "conduit_manning_n"),
    )
    specs = generate_scenarios(cfg, load_parameter_ranges(), load_events_config(), "686ff654f522c87f")
    net = load_network_gpkg(NET_V2)
    for spec in specs:
        res = run_scenario(spec, tmp_path / spec.scenario_id, network=net)
        assert res.status in {"ok", "continuity_warning"}
        summary = pd.read_parquet(res.node_summary_path)
        assert {"node_id", "flood_volume_m3", "max_depth_m"} <= set(summary.columns)
        assert len(summary) > 0
