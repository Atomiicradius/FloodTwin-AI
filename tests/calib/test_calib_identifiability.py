"""Class A unit tests for Role B calibration metrics, P6 guardrail, and identifiability."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from floodtwin.calib.identifiability import analyze_identifiability, parameter_tradeoffs
from floodtwin.calib.metrics import (
    classification_metrics,
    composite_objective,
    depth_metrics,
    ensemble_summary,
    evaluate_inundation_against_observations,
    extent_iou,
)
from floodtwin.calib.protocol import (
    FrozenEnsemble,
    calibrate_ensemble,
    evaluate_heldout,
    run_fair_comparison,
)
from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.contracts import IDENTIFIABILITY_VALUES, ScenarioSpec
from floodtwin.swmm.params import ParameterRange, load_parameter_ranges, midpoint_params
from floodtwin.swmm.rainfall import EventMeta, make_synthetic_hyetograph
from floodtwin.swmm.runner import run_scenario
from tests.swmm.test_swmm_builder_runner import _make_toy_network_gpkg


def test_classification_depth_and_iou_metrics() -> None:
    cls = classification_metrics([True, True, False, False], [True, False, True, False])
    assert cls["n"] == 4
    assert cls["tp"] == 1 and cls["fp"] == 1 and cls["fn"] == 1 and cls["tn"] == 1
    assert cls["precision"] == 0.5
    assert cls["recall"] == 0.5
    assert cls["f1"] == 0.5
    assert cls["csi"] == pytest.approx(1 / 3, abs=1e-4)

    dep = depth_metrics([0.5, 1.0, np.nan], [0.7, 0.8, 0.2])
    assert dep["n"] == 2
    assert dep["mae_m"] == pytest.approx(0.2, abs=1e-4)

    iou = extent_iou(np.array([[1, 1], [0, 0]]), np.array([[1, 0], [1, 0]]))
    assert iou["iou"] == pytest.approx(1 / 3, abs=1e-4)

    obj = composite_objective(
        csi=0.5,
        depth_mae_m=0.2,
        volume_rel_error=0.1,
        weights={"csi_weight": 0.6, "depth_mae_weight": 0.3, "volume_rel_weight": 0.1},
    )
    assert obj == pytest.approx(0.6 * 0.5 + 0.3 * 0.2 + 0.1 * 0.1, abs=1e-5)

    summ = ensemble_summary([0.1, 0.2, 0.3, 0.4, 0.5])
    assert summ["n_ensemble"] == 5
    assert summ["median"] == 0.3


def test_identifiability_classifies_strongly_vs_non_identifiable() -> None:
    rng = np.random.default_rng(7)
    n = 100
    x_strong = rng.uniform(0.0, 10.0, size=n)
    x_noise = rng.uniform(0.0, 10.0, size=n)
    # Objective depends tightly on x_strong (lowest near 0) and not at all on x_noise
    obj = x_strong + 0.05 * rng.normal(size=n)

    df_all = pd.DataFrame({"p_strong": x_strong, "p_noise": x_noise})
    df_acc = df_all[obj <= np.quantile(obj, 0.2)].reset_index(drop=True)
    ranges = {
        "p_strong": ParameterRange("p_strong", "m", 0.0, 10.0, "uniform", "ASSUMED", "test", "all"),
        "p_noise": ParameterRange("p_noise", "m", 0.0, 10.0, "uniform", "ASSUMED", "test", "all"),
    }

    rows = analyze_identifiability(df_all, df_acc, obj, ranges)
    by_name = {r.parameter: r for r in rows}
    assert by_name["p_strong"].identifiability == "STRONGLY_CONSTRAINED"
    assert by_name["p_noise"].identifiability == "NON_IDENTIFIABLE"
    assert all(r.identifiability in IDENTIFIABILITY_VALUES for r in rows)

    corr = parameter_tradeoffs(df_acc)
    assert corr.shape == (2, 2)


def test_p6_heldout_event_rejected_in_calibration(tmp_path: Path) -> None:
    """Principle P6: calibrate_ensemble must refuse any event with role='heldout'."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc)
    heldout_ev = EventMeta(
        event_id="20261005_bengaluru",
        catchment_id="toy",
        exp_class="C_historical",
        role="heldout",
        start_utc=start,
        end_utc=end,
        interval_min=15,
        rainfall_available=True,
    )
    rain = make_synthetic_hyetograph("20261005_bengaluru", start, end, total_rain_mm=50.0)
    target = pd.DataFrame([{"node_id": "N1", "max_depth_m": 1.0, "flood_volume_m3": 100.0}])

    with pytest.raises(ValueError, match="Principle P6"):
        calibrate_ensemble(
            model_label="test",
            exp_class="C_historical",
            network=None,  # type: ignore[arg-type]
            network_version="v1",
            model_version="m1",
            ranges={},
            calibration_events=[(heldout_ev, rain, target)],
            out_dir=tmp_path,
            budget_n=2,
            seed=1,
        )


def test_fair_comparison_and_frozen_ensemble_roundtrip_toy(tmp_path: Path) -> None:
    """End-to-end Class A test of calibrate -> freeze -> load -> held-out evaluation (P8)."""
    gpkg = _make_toy_network_gpkg(tmp_path)
    net = load_network_gpkg(gpkg)
    ranges = load_parameter_ranges(Path("configs/params/ranges.yaml"))
    params = midpoint_params(ranges)
    params["conduit_diameter_m"] = 0.45

    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc)
    ev_cal = EventMeta("syn_cal", "toy", "B_synthetic", "synthetic", start, end, 15, True)
    ev_ho = EventMeta("syn_ho", "toy", "B_synthetic", "synthetic", start, end, 15, True)
    rain_cal = make_synthetic_hyetograph("syn_cal", start, end, total_rain_mm=100.0)
    rain_ho = make_synthetic_hyetograph("syn_ho", start, end, total_rain_mm=120.0)

    truth_cal_spec = ScenarioSpec("t_cal", "B_synthetic", "toy", "syn_cal", "v2", "b1", params, [], 1)
    truth_ho_spec = ScenarioSpec("t_ho", "B_synthetic", "toy", "syn_ho", "v2", "b1", params, [], 2)
    t_cal_df = pd.read_parquet(
        run_scenario(truth_cal_spec, tmp_path / "t_cal", network=net, rainfall_df=rain_cal).node_summary_path
    )
    t_ho_df = pd.read_parquet(
        run_scenario(truth_ho_spec, tmp_path / "t_ho", network=net, rainfall_df=rain_ho).node_summary_path
    )

    fair = run_fair_comparison(
        exp_class="B_synthetic",
        network=net,
        network_version="v2",
        model_version="b1",
        ranges=ranges,
        calibration_events=[(ev_cal, rain_cal, t_cal_df)],
        heldout_events=[(ev_ho, rain_ho, t_ho_df)],
        out_dir=tmp_path / "fair",
        budget_n=3,
        seed=11,
        param_names=["conduit_diameter_m", "rainfall_scale"],
        reconciled_use_connectors=True,
    )
    reloaded = FrozenEnsemble.load(tmp_path / "fair" / "reconciled" / "calibration" / "frozen_ensemble.json")
    assert reloaded.model_label == "reconciled_network"
    assert len(reloaded.accepted_params) >= 2
    assert "syn_ho" in fair.reconciled_heldout["events"]

    # P6 guardrail: evaluating a calibration event as held-out must fail
    with pytest.raises(ValueError, match="Principle P6"):
        evaluate_heldout(
            frozen=reloaded,
            network=net,
            heldout_events=[(ev_cal, rain_cal, t_cal_df)],
            out_dir=tmp_path / "bad_ho",
        )


def test_evaluate_inundation_against_geolocated_observations(tmp_path: Path) -> None:
    """Principle P5: evaluate surface-spread inundation.tif against §6.4 Point observations."""
    import geopandas as gpd
    import rasterio
    from rasterio.transform import from_origin
    from shapely.geometry import Point

    arr = np.zeros((10, 10), dtype=np.float32)
    arr[2:4, 2:4] = 0.60  # flooded cell patch
    tif = tmp_path / "inundation.tif"
    with rasterio.open(
        tif,
        "w",
        driver="GTiff",
        height=10,
        width=10,
        count=1,
        dtype="float32",
        crs="EPSG:32643",
        transform=from_origin(785000.0, 1436000.0, 30.0, 30.0),
        nodata=-9999.0,
    ) as dst:
        dst.write(arr, 1)

    obs = gpd.GeoDataFrame(
        [
            {"obs_id": "O1", "depth_m": 0.50, "observed_flooded": True, "geometry": Point(785075.0, 1435925.0)},
            {"obs_id": "O2", "depth_m": np.nan, "observed_flooded": False, "geometry": Point(785250.0, 1435750.0)},
        ],
        crs="EPSG:32643",
    )
    res = evaluate_inundation_against_observations(tif, obs, buffer_m=30.0)
    assert res["classification"]["n"] == 2
    assert res["classification"]["csi"] == 1.0
    assert res["depth"]["n"] == 1
    assert res["depth"]["mae_m"] == pytest.approx(0.10, abs=1e-3)
    assert "30 m" in res["resolution_caveat"]
