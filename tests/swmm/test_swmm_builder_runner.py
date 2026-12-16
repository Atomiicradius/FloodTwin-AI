"""Class A unit tests for Role B SWMM contracts, params, rainfall, builder, runner, and CLI."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
import yaml
from shapely.geometry import LineString, Point, Polygon

from floodtwin.swmm.builder import LoadedNetwork, build_swmm_inp, load_network_gpkg
from floodtwin.swmm.contracts import Modification, ScenarioSpec
from floodtwin.swmm.params import load_parameter_ranges, midpoint_params, sample_lhs
from floodtwin.swmm.rainfall import (
    check_rainfall_completeness,
    load_events_config,
    make_synthetic_hyetograph,
    validate_rainfall_table,
)
from floodtwin.swmm.run import main as cli_main
from floodtwin.swmm.runner import run_scenario


def _make_toy_network_gpkg(tmp_path: Path) -> Path:
    """Create a minimal 4-node, 3-link + 1-connector EPSG:32643 contract GeoPackage."""
    crs = "EPSG:32643"
    nodes = gpd.GeoDataFrame(
        [
            {"node_id": "N1", "elev_m": 905.0, "node_type": "junction", "node_type_if_connected": "junction", "provenance_elev": "ESTIMATED", "geometry": Point(785000.0, 1435300.0)},
            {"node_id": "N2", "elev_m": 903.0, "node_type": "junction", "node_type_if_connected": "junction", "provenance_elev": "ESTIMATED", "geometry": Point(785000.0, 1435200.0)},
            {"node_id": "N3", "elev_m": 901.0, "node_type": "outfall", "node_type_if_connected": "outfall", "provenance_elev": "ESTIMATED", "geometry": Point(785000.0, 1435100.0)},
            {"node_id": "N4", "elev_m": 904.0, "node_type": "outfall", "node_type_if_connected": "junction", "provenance_elev": "ESTIMATED", "geometry": Point(785100.0, 1435250.0)},
        ],
        crs=crs,
    )
    links = gpd.GeoDataFrame(
        [
            {"link_id": "L1", "from_node": "N1", "to_node": "N2", "hierarchy": "primary", "length_m": 100.0, "evidence_score": 0.9, "evidence_status": "SUPPORTED", "direction_provenance": "INFERRED", "evidence_notes": "ok", "geometry": LineString([(785000.0, 1435300.0), (785000.0, 1435200.0)])},
            {"link_id": "L2", "from_node": "N2", "to_node": "N3", "hierarchy": "primary", "length_m": 100.0, "evidence_score": 0.3, "evidence_status": "DISPUTED", "direction_provenance": "INFERRED", "evidence_notes": "disputed", "geometry": LineString([(785000.0, 1435200.0), (785000.0, 1435100.0)])},
        ],
        crs=crs,
    )
    conns = gpd.GeoDataFrame(
        [
            {"conn_id": "C01", "from_node": "N4", "to_node": "N2", "length_m": 111.8, "geometry": LineString([(785100.0, 1435250.0), (785000.0, 1435200.0)])},
        ],
        crs=crs,
    )
    catchment = gpd.GeoDataFrame(
        [{"catchment_id": "toy", "geometry": Polygon([(784800, 1435000), (785300, 1435000), (785300, 1435500), (784800, 1435500)])}],
        crs=crs,
    )
    gpkg = tmp_path / "toy_network_v2.gpkg"
    nodes.to_file(gpkg, layer="nodes", driver="GPKG")
    links.to_file(gpkg, layer="links", driver="GPKG")
    conns.to_file(gpkg, layer="inferred_connections", driver="GPKG")
    catchment.to_file(gpkg, layer="catchment", driver="GPKG")
    return gpkg


def test_ranges_and_seeded_lhs_reproducible() -> None:
    ranges = load_parameter_ranges(Path("configs/params/ranges.yaml"))
    assert "conduit_diameter_m" in ranges
    assert "burial_depth_m" in ranges
    s1 = sample_lhs(ranges, n_samples=6, seed=42)
    s2 = sample_lhs(ranges, n_samples=6, seed=42)
    assert s1 == s2
    for sample in s1:
        for name, pr in ranges.items():
            assert pr.min_val <= sample[name] <= pr.max_val


def test_contracts_reject_invalid_exp_class() -> None:
    with pytest.raises(ValueError, match="exp_class"):
        ScenarioSpec(
            scenario_id="bad",
            exp_class="INVALID",
            catchment_id="toy",
            event_id="e1",
            network_version="v1",
            model_version="m1",
            params={},
        )


def test_rainfall_rejects_naive_timestamps_and_negative_depth() -> None:
    df_naive = pd.DataFrame(
        {
            "event_id": ["e1"],
            "station_id": ["S1"],
            "timestamp_utc": ["2026-01-01 00:00:00"],
            "rain_mm_per_interval": [5.0],
            "interval_min": [15],
            "quality_flag": ["OK"],
        }
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        validate_rainfall_table(df_naive)

    df_neg = df_naive.copy()
    df_neg["timestamp_utc"] = ["2026-01-01T00:00:00Z"]
    df_neg["rain_mm_per_interval"] = [-1.0]
    with pytest.raises(ValueError, match="non-negative"):
        validate_rainfall_table(df_neg)


def test_synthetic_hyetograph_conserves_total_depth() -> None:
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 3, 0, tzinfo=timezone.utc)
    df = make_synthetic_hyetograph("syn1", start, end, total_rain_mm=90.0, interval_min=15)
    audit = check_rainfall_completeness(df, start, end, interval_min=15)
    assert audit["completeness_ratio"] == 1.0
    assert abs(audit["total_rain_mm"] - 90.0) < 1e-3


def test_events_config_loads() -> None:
    events = load_events_config(Path("configs/events.yaml"))
    assert "20260101_domlur_syn_mod" in events
    assert events["20261005_bengaluru"].role == "heldout"


def test_run_scenario_bit_for_bit_reproducible_and_cli(tmp_path: Path) -> None:
    gpkg = _make_toy_network_gpkg(tmp_path)
    net = load_network_gpkg(gpkg)
    ranges = load_parameter_ranges(Path("configs/params/ranges.yaml"))
    params = midpoint_params(ranges)
    params["conduit_diameter_m"] = 0.35  # small pipe to trigger real surcharge/flooding
    params["burial_depth_m"] = 1.5

    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc)
    rain_df = make_synthetic_hyetograph("20260101_toy", start, end, total_rain_mm=120.0, interval_min=15)
    rain_pq = tmp_path / "rain.parquet"
    rain_df.to_parquet(rain_pq, index=False)

    spec = ScenarioSpec(
        scenario_id="toy_repro",
        exp_class="A_unit",
        catchment_id="toy",
        event_id="20260101_toy",
        network_version="toy_v2",
        model_version="b_v1",
        params=params,
        modifications=[],
        seed=123,
    )

    r1 = run_scenario(spec, tmp_path / "run1", network=net, rainfall_df=rain_df, use_connectors=False)
    r2 = run_scenario(spec, tmp_path / "run2", network=net, rainfall_df=rain_df, use_connectors=False)

    assert r1.model_hash == r2.model_hash
    assert r1.continuity_errors["runoff_pct"] is not None
    assert abs(r1.continuity_errors["runoff_pct"]) < 5.0
    assert abs(r1.continuity_errors["flow_routing_pct"]) < 5.0

    df1 = pd.read_parquet(r1.node_summary_path).drop(columns=["run_id"])
    df2 = pd.read_parquet(r2.node_summary_path).drop(columns=["run_id"])
    pd.testing.assert_frame_equal(df1, df2)
    assert df1["flood_volume_m3"].sum() > 0.0

    # Test connector toggle changes model hash and includes C01
    r_conn = run_scenario(
        spec,
        tmp_path / "run_conn",
        network=net,
        rainfall_df=rain_df,
        use_connectors=True,
    )
    assert r_conn.model_hash != r1.model_hash
    assert "C01" in r_conn.inp_path.read_text(encoding="utf-8")

    # Test CLI entry point
    spec_yaml = tmp_path / "spec.yaml"
    spec_yaml.write_text(yaml.safe_dump(spec.to_dict()), encoding="utf-8")
    rc = cli_main(
        [
            "--scenario",
            str(spec_yaml),
            "--out-dir",
            str(tmp_path / "cli_run"),
            "--network",
            str(gpkg),
            "--rainfall",
            str(rain_pq),
        ]
    )
    assert rc == 0
    assert (tmp_path / "cli_run" / "node_summary.parquet").exists()
    assert (tmp_path / "cli_run" / "manifest.json").exists()

    # Test invert_slope_direction modification reverses link direction cleanly
    spec_rev = ScenarioSpec(
        scenario_id="toy_rev",
        exp_class="A_unit",
        catchment_id="toy",
        event_id="20260101_toy",
        network_version="toy_v2",
        model_version="b_v1",
        params=params,
        modifications=[Modification(kind="invert_slope_direction", target="L1", value=True)],
        seed=123,
    )
    r_rev = run_scenario(spec_rev, tmp_path / "run_rev", network=net, rainfall_df=rain_df, use_connectors=False)
    assert r_rev.model_hash != r1.model_hash
    assert "L1               N2               N1" in r_rev.inp_path.read_text(encoding="utf-8")


def test_common_contract_identity_and_v1_1_ranges(tmp_path: Path) -> None:
    """Verify Role B re-exports floodtwin.common contracts and supports loguniform + per-node invert perturbation."""
    from floodtwin.common import Modification as CommonMod
    from floodtwin.common import ScenarioSpec as CommonSpec

    assert ScenarioSpec is CommonSpec
    assert Modification is CommonMod

    ranges = load_parameter_ranges(Path("configs/params/ranges.yaml"))
    assert ranges["infiltration_green_ampt_conductivity_mm_per_hr"].distribution == "loguniform"
    samples = sample_lhs(
        ranges, n_samples=20, seed=99, param_names=["infiltration_green_ampt_conductivity_mm_per_hr"]
    )
    vals = [s["infiltration_green_ampt_conductivity_mm_per_hr"] for s in samples]
    assert all(0.3 <= v <= 29.9 for v in vals)
    # Log-uniform median should be near geometric mean (~3.0), well below arithmetic midpoint (~15.1)
    assert sorted(vals)[len(vals) // 2] < 8.0

    # Per-node invert perturbation changes model hash when non-zero
    gpkg = _make_toy_network_gpkg(tmp_path)
    net = load_network_gpkg(gpkg)
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc)
    rain_df = make_synthetic_hyetograph("20260101_toy", start, end, total_rain_mm=80.0)
    p0 = midpoint_params(ranges)
    p0["invert_elevation_offset_m"] = 0.0
    p1 = dict(p0)
    p1["invert_elevation_offset_m"] = 0.25
    from floodtwin.swmm.contracts import load_swmm_config

    cfg = load_swmm_config()
    b0 = build_swmm_inp(net, rain_df, ScenarioSpec("s0", "A_unit", "toy", "e", "v", "m", p0, [], 7), cfg)
    b1 = build_swmm_inp(net, rain_df, ScenarioSpec("s1", "A_unit", "toy", "e", "v", "m", p1, [], 7), cfg)
    assert b0.inp_hash != b1.inp_hash
