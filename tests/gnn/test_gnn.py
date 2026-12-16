"""Class A unit tests for the Role C GNN surrogate (floodtwin.gnn)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")

from floodtwin.gnn.benchmark import CostModel, break_even, cost_curves  # noqa: E402
from floodtwin.gnn.graph import ScenarioArrays, global_features, load_fixed_graph  # noqa: E402
from floodtwin.gnn.model import FloodGNN, LossWeights, loss_terms, lower_rainfall  # noqa: E402
from floodtwin.gnn.train import TrainConfig, evaluate, predict, train_model  # noqa: E402
from floodtwin.uncertainty._role_b import EventMeta, ParameterRange  # noqa: E402

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
T1 = datetime(2026, 1, 1, 6, tzinfo=timezone.utc)


def _toy_catchment(tmp: Path) -> Path:
    """4-node chain a -> b -> c -> d plus an inferred connector e -> c."""
    nodes = pd.DataFrame(
        {
            "node_id": list("abcde"),
            "x_m": 0.0,
            "y_m": 0.0,
            "elev_m": [10.0, 8.0, 6.0, 4.0, 9.0],
            "upstream_area_km2": [0.1, 0.3, 0.6, 1.0, 0.1],
            "sink_depth_m": [0.0, 0.5, 0.2, 0.0, 0.0],
            "is_outfall_mapped": [0, 0, 0, 1, 1],
            "is_outfall_if_connected": [0, 0, 0, 1, 0],
            "degree": [1, 2, 3, 1, 1],
        }
    )
    edges = pd.DataFrame(
        {
            "edge_id": ["ab", "bc", "cd", "ec"],
            "from_node": list("abce"),
            "to_node": list("bcdc"),
            "length_m": [100.0, 200.0, 300.0, 50.0],
            "dz_m": [2.0, 2.0, 2.0, 3.0],
            "slope_dem": [0.02, 0.01, 0.007, 0.06],
            "terrain_index": 0.5,
            "imagery_evidence": np.nan,
            "evidence_score": 0.5,
            "is_inferred": [0, 0, 0, 1],
            "class_primary": [1, 1, 1, 0],
            "class_secondary": 0,
            "class_tertiary": [0, 0, 0, 1],
            "class_other": 0,
            "status_verified": 0,
            "status_supported": [1, 0, 1, 0],
            "status_disputed": [0, 1, 0, 0],
            "status_unverified": [0, 0, 0, 1],
        }
    )
    nodes.to_parquet(tmp / "gnn_node_features.parquet")
    edges.to_parquet(tmp / "gnn_edge_features.parquet")
    return tmp


def test_fixed_graph_uses_mapped_links_both_directions(tmp_path: Path) -> None:
    g = load_fixed_graph(_toy_catchment(tmp_path), list("abcde"))
    assert g.edge_ids == ("ab", "bc", "cd")  # inferred connector excluded (fixed topology)
    assert g.edge_index.shape == (2, 6)
    assert g.edge_index[:, 0].tolist() == [0, 1] and g.edge_index[:, 3].tolist() == [1, 0]
    assert set(g.edge_static[:, -1]) == {1.0, -1.0}
    assert np.isfinite(g.node_static).all() and np.isfinite(g.edge_static).all()


def test_missing_feature_files_explain_how_to_make_them(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Role A's pipeline"):
        load_fixed_graph(tmp_path)


def test_global_features_scaling() -> None:
    ranges = {
        "rainfall_scale": ParameterRange(
            "rainfall_scale", "-", 0.7, 1.3, "uniform", "ASSUMED", "t", "all"
        )
    }
    events = {
        "ev": EventMeta(
            "ev",
            "toy",
            "B_synthetic",
            "synthetic",
            T0,
            T1,
            15,
            True,
            total_rain_mm=80.0,
            peak_intensity_mm_hr=50.0,
        )
    }
    g = global_features(
        pd.DataFrame({"rainfall_scale": [0.7, 1.3]}),
        ["ev", "ev"],
        ranges,
        events,
        ["rainfall_scale"],
    )
    np.testing.assert_allclose(g, [[0.0, 0.56, 0.35], [1.0, 1.04, 0.65]])


def test_lower_rainfall_keeps_features_consistent() -> None:
    w = LossWeights(
        rain_scale_index=0,
        rain_scale_min=0.7,
        rain_scale_span=0.6,
        rain_amount_indices=(1, 2),
        rain_step=0.1,
    )
    g = torch.tensor([[0.5, 0.8, 0.5]])  # rainfall_scale = 1.0
    low = lower_rainfall(g, w)
    assert float(low[0, 0]) == pytest.approx((0.9 - 0.7) / 0.6)
    assert low[0, 1:].tolist() == pytest.approx([0.72, 0.45])


def _toy_data(tmp: Path, n: int = 120, seed: int = 0):
    graph = load_fixed_graph(_toy_catchment(tmp), list("abcde"))
    rng = np.random.default_rng(seed)
    rain = rng.uniform(0, 1, n)
    g = np.column_stack(
        [rain, rng.uniform(0, 1, n), 0.8 * (0.7 + 0.6 * rain), 0.5 * (0.7 + 0.6 * rain)]
    )
    # more rain -> more flooding, growing downstream; e never floods
    vol = np.outer(rain * 500, [0.2, 0.5, 1.0, 0.0, 0.0]) + np.outer(g[:, 1] * 50, [0, 0, 1, 0, 0])
    data = ScenarioArrays(
        np.array([f"s{i}" for i in range(n)]),
        np.array(["ev"] * n),
        g,
        np.log1p(vol),
        (vol > 1.0).astype(float),
        0.7 + 0.6 * rain,
    )
    w = LossWeights(
        rain_scale_index=0, rain_scale_min=0.7, rain_scale_span=0.6, rain_amount_indices=(2, 3)
    )
    return graph, data, w


def test_model_outputs_are_nonnegative_and_shaped(tmp_path: Path) -> None:
    graph, data, _ = _toy_data(tmp_path, n=8)
    model = FloodGNN(
        graph.node_static.shape[1], graph.edge_static.shape[1], 4, hidden=16, n_layers=2
    )
    vol, prob, secs = predict(model, graph, data.globals_)
    assert vol.shape == (8, 5) and prob.shape == (8, 5)
    assert (vol >= 0).all() and ((prob >= 0) & (prob <= 1)).all() and secs >= 0


def test_physics_terms_present_only_when_weighted(tmp_path: Path) -> None:
    graph, data, w = _toy_data(tmp_path, n=8)
    model = FloodGNN(graph.node_static.shape[1], graph.edge_static.shape[1], 4, 16, 2)
    args = (
        torch.tensor(graph.node_static, dtype=torch.float32),
        torch.tensor(graph.edge_static, dtype=torch.float32),
        torch.tensor(graph.edge_index),
        torch.tensor(data.globals_, dtype=torch.float32),
        torch.tensor(data.y_log_volume, dtype=torch.float32),
        torch.tensor(data.y_surcharged, dtype=torch.float32),
    )
    base = loss_terms(model, *args, w)
    assert set(base) == {"volume", "surcharge", "total"}
    phys = loss_terms(
        model, *args, LossWeights(**{**w.__dict__, "consistency": 1.0, "monotone_rain": 1.0})
    )
    assert {"consistency", "monotone_rain"} <= set(phys)
    assert float(phys["total"]) >= float(base["total"]) - 1e-6


def test_training_learns_and_is_reproducible(tmp_path: Path) -> None:
    graph, data, w = _toy_data(tmp_path)
    tr, va, te = (
        data.subset(np.arange(80)),
        data.subset(np.arange(80, 100)),
        data.subset(np.arange(100, 120)),
    )
    cfg = TrainConfig(hidden=16, n_layers=2, max_epochs=60, patience=60, seed=3, threads=1)
    m1, info = train_model(graph, tr, va, w, cfg)
    m2, _ = train_model(graph, tr, va, w, cfg)
    assert info["history"][-1]["val_volume_mse"] < info["history"][0]["val_volume_mse"]
    p1, _, _ = predict(m1, graph, te.globals_)
    p2, _, _ = predict(m2, graph, te.globals_)
    np.testing.assert_allclose(p1, p2, rtol=1e-5, atol=1e-4)  # same seed, same model
    ev = evaluate(m1, graph, te, w)
    assert ev["n_scenarios"] == 20 and ev["total_volume_rel_error_median"] < 0.5


# --- benchmark ------------------------------------------------------------------------------


def test_break_even_matches_brute_force() -> None:
    cm = CostModel(
        t_swmm=1.0,
        t_inference=0.001,
        t_training_data=1000.0,
        t_training=200.0,
        verify_fraction=0.02,
        verify_min=20,
    )
    n_star = break_even(cm)
    ns = np.arange(1, 5000)
    brute = int(ns[np.argmax(cm.t_surrogate(ns) < cm.t_direct(ns))])
    assert n_star == brute
    assert cm.t_surrogate(n_star) < cm.t_direct(n_star)
    assert cm.t_surrogate(n_star - 1) >= cm.t_direct(n_star - 1)


def test_no_break_even_when_inference_not_cheaper() -> None:
    cm = CostModel(t_swmm=1.0, t_inference=0.99, t_training_data=10.0, t_training=1.0)
    assert break_even(cm) is None


def test_break_even_before_verification_kink() -> None:
    cm = CostModel(
        t_swmm=1.0,
        t_inference=0.0,
        t_training_data=10.0,
        t_training=0.0,
        verify_fraction=0.01,
        verify_min=20,
    )  # kink at N = 2000
    assert break_even(cm) == 31  # 10 + 20 verification runs must be beaten


def test_cost_curves_table() -> None:
    cm = CostModel(t_swmm=2.0, t_inference=0.01, t_training_data=100.0, t_training=10.0)
    cc = cost_curves(cm, np.array([10, 100]))
    assert list(cc.columns) == ["n_scenarios", "t_swmm_s", "t_gnn_s"]
    assert cc["t_swmm_s"].tolist() == [20.0, 200.0]


# --- provenance, ablation summary, figures --------------------------------------------------


def test_resolve_dir_maps_results_prefix_only(tmp_path: Path) -> None:
    from floodtwin.gnn.provenance import resolve_dir

    assert resolve_dir("results/c007", tmp_path) == tmp_path / "c007"
    assert resolve_dir("results/c007", None) == Path("results/c007")
    assert resolve_dir("data/processed/x", tmp_path) == Path("data/processed/x")


def test_ablation_summary_over_seeds() -> None:
    from floodtwin.gnn.ablation import SUMMARY_METRICS, summarize

    rows = []
    for name, base in [("baseline", 0.04), ("no_graph", 0.10)]:
        for k, seed in enumerate([1, 2, 3]):
            rows.append(
                {"name": name, "seed": seed, **{m: base + 0.01 * k for m in SUMMARY_METRICS}}
            )
    s = summarize(pd.DataFrame(rows)).set_index("name")
    assert s.loc["baseline", "n_seeds"] == 3
    assert s.loc["baseline", "total_volume_rel_error_median_mean"] == pytest.approx(0.05)
    assert s.loc["no_graph", "total_volume_rel_error_median_sd"] == pytest.approx(0.01)
    assert s.loc["no_graph", "train_time_s_max"] == pytest.approx(0.12)


def test_gnn_figures_from_minimal_tables(tmp_path: Path) -> None:
    from floodtwin.gnn.benchmark import CostModel, cost_curves, summary
    from floodtwin.gnn.figures import make_figures

    metrics = []
    for split, n in [("random", 200), ("random", 1000), ("heldout_event:ev2", 800)]:
        for v in ("baseline", "physics"):
            metrics.append(
                {
                    "split": split,
                    "variant": v,
                    "n_train": n,
                    "n_scenarios": 50,
                    "node_volume_mae_m3": 1000.0 / n * 200,
                    "total_volume_rel_error_median": 0.3 if "held" in split else 0.05,
                }
            )
    pd.DataFrame(metrics).to_csv(tmp_path / "gnn_metrics.csv", index=False)
    cm = CostModel(t_swmm=0.5, t_inference=1e-4, t_training_data=100.0, t_training=50.0)
    cc = cost_curves(cm, np.array([10, 100, 1000, 10000]))
    cc["variant"], cc["n_train"] = "baseline", 1000
    cc.to_csv(tmp_path / "cost_curves.csv", index=False)
    pd.DataFrame(
        [
            {
                "variant": "baseline",
                "n_train": 1000,
                "total_volume_rel_error_median": 0.05,
                **summary(cm),
            }
        ]
    ).to_csv(tmp_path / "break_even.csv", index=False)
    paths = make_figures(tmp_path)
    assert {p.name for p in paths} == {"learning_curve.png", "extrapolation.png", "cost_curves.png"}
    assert all(p.stat().st_size > 0 for p in paths)


def test_gnn_benchmark_file_passes_d008_validator(tmp_path: Path) -> None:
    import json

    from floodtwin.common.result_schemas import compute_break_even, validate_gnn_benchmark
    from floodtwin.gnn.benchmark import CostModel, summary
    from floodtwin.gnn.result_files import write_gnn_benchmark

    base = {"node_volume_rmse_m3": 300.0, "flooded_node_f1": 0.99, "n_scenarios": 40}
    rows = [
        {
            "split": "random",
            "variant": "baseline",
            "n_train": n,
            "node_volume_mae_m3": 2000.0 / n * 100,
            "total_volume_rel_error_median": 0.04,
            **base,
        }
        for n in (100, 200)
    ]
    rows.append(
        {
            "split": "heldout_event:ev2",
            "variant": "baseline",
            "n_train": 150,
            "node_volume_mae_m3": 250.0,
            "total_volume_rel_error_median": 0.3,
            **base,
        }
    )
    pd.DataFrame(rows).to_csv(tmp_path / "gnn_metrics.csv", index=False)
    cm = CostModel(t_swmm=0.5, t_inference=1e-4, t_training_data=100.0, t_training=20.0)
    pd.DataFrame(
        [
            {
                "variant": "baseline",
                "n_train": 200,
                "total_volume_rel_error_median": 0.04,
                **summary(cm),
            }
        ]
    ).to_csv(tmp_path / "break_even.csv", index=False)
    (tmp_path / "gnn_manifest.json").write_text(
        json.dumps(
            {
                "exp_id": "cg",
                "exp_class": "B_synthetic",
                "network_version": "nv",
                "model_version": "role_b_v1",
                "seed": {"split": 1, "train": 2},
                "config": {"gnn": {"catchment_dir": "data/processed/toy", "n_val": 50}},
                "hardware": {"cpu_count": 4},
                "model_parameters": 10,
                "git_commit": "abc",
                "git_dirty": False,
                "dataset": {"provenance": {"exp_id": "cd"}},
                "screening": {"top_k": 20, "top_k_overlap": 0.75, "pool_size": 400},
            }
        )
    )
    p = write_gnn_benchmark(tmp_path)
    assert p is not None
    doc = json.loads(p.read_text())
    assert validate_gnn_benchmark(doc) == []
    assert [t["split"] for t in doc["targets"]] == ["heldout_event"]
    assert doc["break_even_n"] == compute_break_even(doc["timing"])
    assert doc["timing"]["t_verification_s"] == pytest.approx(20 * 0.5)
