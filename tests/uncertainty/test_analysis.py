"""Class A unit tests for Role C summaries, sensitivity and interaction analysis.

These use hand-built tables with known answers; no SWMM runs.
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
import pytest

from floodtwin.common import ScenarioSpec
from floodtwin.swmm.params import ParameterRange
from floodtwin.uncertainty.interactions import (
    Factor,
    factorial_combinations,
    factorial_effects,
    make_factorial_specs,
    node_effects,
    permutation_combos,
    summarize_effects,
)
from floodtwin.uncertainty.sampling import unit_design
from floodtwin.uncertainty.sensitivity import morris_indices, sobol_indices
from floodtwin.uncertainty.summary import (
    ROBUST_DRY,
    ROBUST_FLOODED,
    UNCERTAIN,
    classify_sequence,
    flood_frequency,
    make_sweep_specs,
    monotonicity_from_sweeps,
    scenario_envelope,
    scenario_totals,
)


def _spec(sid: str, **params: float) -> ScenarioSpec:
    return ScenarioSpec(
        sid,
        "B_synthetic",
        "toy",
        "ev",
        "x" * 16,
        "role_b_v1",
        params or {"rainfall_scale": 1.2, "conduit_manning_n": 0.02},
        [],
        1,
    )


# --- summaries ------------------------------------------------------------------------------


def _nodes() -> pd.DataFrame:
    rows = []
    for s in range(10):
        rows += [
            {
                "scenario_id": f"s{s}",
                "event_id": "ev",
                "node_id": "A",
                "flood_volume_m3": 100.0 + s,
                "max_depth_m": 1.0,
            },
            {
                "scenario_id": f"s{s}",
                "event_id": "ev",
                "node_id": "B",
                "flood_volume_m3": 0.0,
                "max_depth_m": 0.2,
            },
            {
                "scenario_id": f"s{s}",
                "event_id": "ev",
                "node_id": "C",
                "flood_volume_m3": 50.0 if s < 5 else 0.0,
                "max_depth_m": 0.5,
            },
        ]
    return pd.DataFrame(rows)


def test_envelope_values() -> None:
    env = scenario_envelope(_nodes(), "flood_volume_m3", lower=0.0, upper=1.0).set_index("node_id")
    assert env.loc["A", "median"] == pytest.approx(104.5)
    assert env.loc["A", "q_lower"] == 100.0 and env.loc["A", "q_upper"] == 109.0
    assert env.loc["A", "n_scenarios"] == 10
    with pytest.raises(ValueError):
        scenario_envelope(_nodes(), "flood_volume_m3", lower=0.9, upper=0.1)


def test_flood_frequency_and_robustness() -> None:
    f = flood_frequency(_nodes(), threshold_m3=1.0).set_index("node_id")
    assert f.loc["A", "flood_frequency"] == 1.0 and f.loc["A", "robustness"] == ROBUST_FLOODED
    assert f.loc["B", "robustness"] == ROBUST_DRY
    assert f.loc["C", "flood_frequency"] == 0.5 and f.loc["C", "robustness"] == UNCERTAIN


def test_scenario_totals() -> None:
    t = scenario_totals(_nodes(), threshold_m3=1.0).set_index("scenario_id")
    assert t.loc["s0", "total_flood_volume_m3"] == 150.0
    assert t.loc["s0", "flooded_nodes"] == 2 and t.loc["s9", "flooded_nodes"] == 1


@pytest.mark.parametrize(
    "y,shape",
    [
        ([0, 10, 20, 30], "INCREASING"),
        ([30, 20, 10, 0], "DECREASING"),
        ([5, 5.1, 5.05, 5.0], "FLAT"),
        ([0, 30, 10, 40], "NON_MONOTONIC"),
        ([0, 10, 10.2, 20], "INCREASING"),  # small wobble within tolerance
        ([2.117, 2.0228, 2.4593, 2.6137, 2.6406], "INCREASING"),  # small steps, clear overall rise
        ([10.5, 11.9, 13.4, 11.1, 13.3], "NON_MONOTONIC"),  # 2.3 fall after a rise
        ([3.0, 2.6, 2.2, 2.4], "DECREASING"),  # small rise at the end is within tolerance
    ],
)
def test_classify_sequence(y: list[float], shape: str) -> None:
    assert classify_sequence(y, rel_tol=0.01, abs_tol=0.5) == shape


def test_sweep_specs_and_monotonicity() -> None:
    ranges = {
        "rainfall_scale": ParameterRange(
            "rainfall_scale", "-", 0.7, 1.3, "uniform", "ASSUMED", "t", "all"
        )
    }
    specs = make_sweep_specs([_spec("b0"), _spec("b1")], "rainfall_scale", [0.7, 1.0, 1.3], ranges)
    assert len(specs) == 6 and specs[2].params["rainfall_scale"] == 1.3
    assert specs[0].scenario_id == "b0_swrainfall_scale_0"
    with pytest.raises(ValueError):
        make_sweep_specs([_spec("b0")], "rainfall_scale", [0.5, 1.0, 1.3], ranges)
    rows = []
    for s in specs:
        k = int(s.scenario_id[-1])
        rows.append(
            {
                "scenario_id": s.scenario_id,
                "event_id": "ev",
                "node_id": "up",
                "flood_volume_m3": 10.0 * k,
            }
        )
        rows.append(
            {
                "scenario_id": s.scenario_id,
                "event_id": "ev",
                "node_id": "odd",
                "flood_volume_m3": [0.0, 50.0, 10.0][k],
            }
        )
    shapes = monotonicity_from_sweeps(pd.DataFrame(rows), "rainfall_scale")
    got = shapes.groupby("node_id")["shape"].unique().map(list).to_dict()
    assert got == {"up": ["INCREASING"], "odd": ["NON_MONOTONIC"]}


# --- sensitivity ----------------------------------------------------------------------------


def test_morris_ranks_influential_parameter_first() -> None:
    names = ["strong", "weak", "none"]
    unit = unit_design("morris", 20, 3, seed=3)
    ids = [f"m{i}" for i in range(len(unit))]
    y = 10 * unit[:, 0] + 1 * unit[:, 1]
    res = morris_indices(names, unit, pd.DataFrame({"scenario_id": ids, "y": y}), ids, "y", seed=0)
    assert list(res["parameter"]) == ["strong", "weak", "none"]
    assert res.loc[0, "mu_star"] == pytest.approx(10.0, rel=1e-6)
    assert res.loc[2, "mu_star"] == pytest.approx(0.0, abs=1e-9)


def test_sobol_detects_interaction_only_parameter() -> None:
    names = ["a", "b", "c"]
    unit = unit_design("saltelli", 256, 3, seed=1)
    ids = [f"s{i}" for i in range(len(unit))]
    y = unit[:, 0] + 4 * (unit[:, 1] - 0.5) * (unit[:, 2] - 0.5)  # b, c act only together
    first, second = sobol_indices(
        names, pd.DataFrame({"scenario_id": ids, "y": y}), ids, "y", seed=0
    )
    f = first.set_index("parameter")
    # exact: Var(a) = 1/12, Var(interaction) = 16/144, so S1_a = 0.429, ST_b = ST_c = 0.571
    assert f.loc["a", "S1"] == pytest.approx(0.429, abs=0.08)
    assert f.loc["b", "S1"] == pytest.approx(0.0, abs=0.06)
    assert f.loc["b", "ST"] == pytest.approx(0.571, abs=0.1)
    s2 = second.set_index(["parameter_a", "parameter_b"])["S2"]
    assert s2.loc[("b", "c")] > 0.1


def test_missing_design_point_is_an_error() -> None:
    unit = unit_design("morris", 4, 2, seed=0)
    ids = [f"m{i}" for i in range(len(unit))]
    totals = pd.DataFrame({"scenario_id": ids[:-1], "y": np.ones(len(ids) - 1)})
    with pytest.raises(ValueError, match="no usable run"):
        morris_indices(["a", "b"], unit, totals, ids, "y", seed=0)


# --- interactions ---------------------------------------------------------------------------

FACTORS = [
    Factor("unblock", "blockage", "disputed", 0.0),
    Factor(
        "rain_ref", "rainfall_scale", "global", normalize_param="rainfall_scale", normalize_to=1.0
    ),
    Factor("connect", "connection", "global", True),
]


def _factorial_totals(fn, members=("m0", "m1")) -> pd.DataFrame:
    rows = []
    for m in members:
        for combo in itertools.product((0, 1), repeat=3):
            tag = "".join(map(str, combo))
            rows.append({"scenario_id": f"{m}_f{tag}", "event_id": "ev", "y": fn(*combo)})
    return pd.DataFrame(rows)


def test_factorial_specs_modifications() -> None:
    specs = make_factorial_specs([_spec("m0")], FACTORS)
    assert len(specs) == 8 and specs[0].scenario_id == "m0_f000" and specs[0].modifications == []
    allon = specs[-1]
    assert allon.scenario_id == "m0_f111" and [m.kind for m in allon.modifications] == [
        "blockage",
        "rainfall_scale",
        "connection",
    ]
    assert allon.modifications[1].value == pytest.approx(1.0 / 1.2)  # brings 1.2 back to 1.0
    with pytest.raises(ValueError, match="permutation Shapley"):
        factorial_combinations(7)


def test_additive_effects_have_zero_interaction() -> None:
    # F = 100 - 10a - 5b - 1c  ->  Δ_i = 10, 5, 1; no interaction
    eff = factorial_effects(
        _factorial_totals(lambda a, b, c: 100 - 10 * a - 5 * b - c), FACTORS, "y"
    )
    m0 = eff[eff["base_id"] == "m0"].set_index(["effect_type", "effect"])["delta"]
    assert m0[("individual", "unblock")] == pytest.approx(10)
    assert m0[("combined", "unblock+rain_ref+connect")] == pytest.approx(16)
    assert m0[("interaction", "unblock+rain_ref+connect")] == pytest.approx(0)
    assert m0[("shapley", "unblock")] == pytest.approx(10)
    assert m0.xs("pairwise_interaction").abs().max() == pytest.approx(0)


def test_interacting_effects_and_shapley_sum() -> None:
    # unblocking only helps when rain is normalized too: F = 100 - 20*a*b - 2c
    eff = factorial_effects(
        _factorial_totals(lambda a, b, c: 100 - 20 * a * b - 2 * c), FACTORS, "y"
    )
    m0 = eff[eff["base_id"] == "m0"].set_index(["effect_type", "effect"])["delta"]
    assert m0[("individual", "unblock")] == pytest.approx(0)
    assert m0[("interaction", "unblock+rain_ref+connect")] == pytest.approx(20)
    assert m0[("pairwise_interaction", "unblock+rain_ref")] == pytest.approx(20)
    assert m0[("shapley", "unblock")] == pytest.approx(10)  # interaction split evenly
    assert m0.xs("shapley").sum() == pytest.approx(m0[("combined", "unblock+rain_ref+connect")])


def test_sampled_shapley_converges_to_exact() -> None:
    totals = _factorial_totals(lambda a, b, c: 100 - 20 * a * b - 2 * c - 3 * a * c)
    exact = factorial_effects(totals, FACTORS, "y")
    perms, combos = permutation_combos(3, 3000, seed=4)
    sampled = factorial_effects(
        totals[totals["scenario_id"].str[-3:].isin(["".join(map(str, c)) for c in combos])],
        FACTORS,
        "y",
        permutations=perms,
    )
    e = exact[exact["effect_type"] == "shapley"].groupby("effect")["delta"].mean()
    s = sampled[sampled["effect_type"] == "shapley"].groupby("effect")["delta"].mean()
    for name in e.index:
        assert s[name] == pytest.approx(e[name], abs=0.6)


def test_incomplete_factorial_rejected_and_summary() -> None:
    totals = _factorial_totals(lambda a, b, c: 100 - 10 * a)
    with pytest.raises(ValueError, match="factorial runs present"):
        factorial_effects(totals.iloc[:-1], FACTORS, "y")
    s = summarize_effects(factorial_effects(totals, FACTORS, "y"))
    row = s[(s["effect_type"] == "individual") & (s["effect"] == "unblock")].iloc[0]
    assert row["median_delta"] == pytest.approx(10) and row["share_members_reduced"] == 1.0


def test_node_effects_catch_downstream_worsening() -> None:
    rows = []
    for combo in itertools.product((0, 1), repeat=3):
        tag = "".join(map(str, combo))
        a = combo[0]
        rows.append(
            {
                "scenario_id": f"m0_f{tag}",
                "event_id": "ev",
                "node_id": "target",
                "flood_volume_m3": 100.0 - 60 * a,
            }
        )
        rows.append(
            {
                "scenario_id": f"m0_f{tag}",
                "event_id": "ev",
                "node_id": "downstream",
                "flood_volume_m3": 10.0 + 25 * a,
            }
        )
    ne = node_effects(pd.DataFrame(rows), FACTORS).set_index(["node_id", "effect"])["delta"]
    assert ne[("target", "unblock")] == 60 and ne[("downstream", "unblock")] == -25


def test_factor_validation() -> None:
    with pytest.raises(ValueError):
        Factor("bad name", "blockage", "disputed", 0.0)
    with pytest.raises(ValueError):
        Factor("x", "roughness", "global", normalize_param="conduit_manning_n")
    with pytest.raises(ValueError, match="unknown factor keys"):
        Factor.from_dict({"name": "x", "kind": "blockage", "target": "g", "val": 1})


def test_envelope_figures_smoke(tmp_path):
    import json

    import pandas as pd

    from floodtwin.uncertainty.figures import make_figures

    ev = "20260101_domlur_syn_mod"
    pd.DataFrame(
        {
            "scenario_id": [f"s{i}" for i in range(10)],
            "event_id": ev,
            "total_flood_volume_m3": [1e6 + 1e5 * i for i in range(10)],
            "flooded_nodes": 5,
            "max_node_depth_m": 1.0,
        }
    ).to_csv(tmp_path / "scenario_totals.csv", index=False)
    pd.DataFrame(
        {
            "event_id": ev,
            "node_id": ["a", "b", "c"],
            "n_scenarios": 10,
            "flood_frequency": [1.0, 0.5, 0.0],
            "robustness": ["ROBUST_FLOODED", "UNCERTAIN", "ROBUST_DRY"],
        }
    ).to_csv(tmp_path / "flood_frequency.csv", index=False)
    (tmp_path / "experiment_manifest.json").write_text(
        json.dumps({"exp_class": "B_synthetic", "config": {"analysis": {"type": "envelope"}}})
    )
    paths = make_figures(tmp_path)
    assert [p.name for p in paths] == ["envelope_total_volume.png", "flood_frequency.png"]


def _manifest(kind, extra=None):
    return {
        "exp_id": "cx",
        "exp_class": "B_synthetic",
        "network_version": "686ff654f522c87f",
        "model_version": "role_b_v1",
        "seed": 7,
        "git_commit": "abc",
        "git_dirty": False,
        "config": {
            "generator": {"catchment_id": "toy"},
            "analysis": {"type": kind, **(extra or {})},
        },
    }


SETTINGS = {
    "envelope": {"lower_quantile": 0.05, "upper_quantile": 0.95, "flood_volume_threshold_m3": 1.0}
}


def test_envelope_summary_passes_d008_validator(tmp_path):
    import json

    import pandas as pd

    from floodtwin.common.result_schemas import validate_ensemble_summary
    from floodtwin.uncertainty.result_files import write_ensemble_summaries

    ev = "20260101_toy"
    sids = [f"s{i}" for i in range(6)]
    pd.DataFrame(
        {
            "scenario_id": sids,
            "event_id": ev,
            "total_flood_volume_m3": [10.0 * (i + 1) for i in range(6)],
            "flooded_nodes": [1, 1, 2, 2, 2, 2],
            "max_node_depth_m": 1.0,
        }
    ).to_csv(tmp_path / "scenario_totals.csv", index=False)
    rows = [
        {"scenario_id": s, "event_id": ev, "node_id": n, "flood_volume_m3": v}
        for i, s in enumerate(sids)
        for n, v in (("a", 5.0 * i), ("b", 0.0))
    ]
    pd.DataFrame(rows).to_parquet(tmp_path / "nodes.parquet")
    (tmp_path / "experiment_manifest.json").write_text(json.dumps(_manifest("envelope")))
    (p,) = write_ensemble_summaries(tmp_path, SETTINGS)
    doc = json.loads(p.read_text())
    assert validate_ensemble_summary(doc) == []
    node_a = next(o for o in doc["outputs"] if o.get("node_id") == "a")
    assert node_a["fraction_flooded"] == pytest.approx(5 / 6)
    assert doc["n_scenarios"] == 6 and doc["interval_pct"] == [5, 95]


def test_factorial_summary_interaction_identity(tmp_path):
    import json

    import pandas as pd

    from floodtwin.common.result_schemas import validate_ensemble_summary
    from floodtwin.uncertainty.result_files import write_ensemble_summaries

    factors = [
        {"name": "fa", "kind": "blockage", "target": "disputed", "value": 0.0},
        {"name": "fb", "kind": "roughness", "target": "global", "value": 0.8},
    ]
    tot, nodes = [], []
    for m in range(3):
        for bits, vol in {"00": 100, "10": 90, "01": 80, "11": 75}.items():
            sid = f"b{m}_f{bits}"
            v = vol + m
            tot.append(
                {
                    "scenario_id": sid,
                    "event_id": "20260101_toy",
                    "total_flood_volume_m3": v,
                    "flooded_nodes": 2,
                    "max_node_depth_m": 1.0,
                }
            )
            # node "y" gets worse when fa is on (downstream worsening)
            ny = 10.0 + (5.0 if bits[0] == "1" else 0.0)
            nodes += [
                {
                    "scenario_id": sid,
                    "event_id": "20260101_toy",
                    "node_id": "x",
                    "flood_volume_m3": v - ny,
                },
                {
                    "scenario_id": sid,
                    "event_id": "20260101_toy",
                    "node_id": "y",
                    "flood_volume_m3": ny,
                },
            ]
    pd.DataFrame(tot).to_csv(tmp_path / "scenario_totals.csv", index=False)
    pd.DataFrame(nodes).to_parquet(tmp_path / "nodes.parquet")
    (tmp_path / "experiment_manifest.json").write_text(
        json.dumps(_manifest("factorial", {"factors": factors}))
    )
    (p,) = write_ensemble_summaries(tmp_path, SETTINGS)
    doc = json.loads(p.read_text())
    assert validate_ensemble_summary(doc) == []
    inter = doc["interactions"][0]
    assert inter["individual_effects_m3"] == {"fa": 10.0, "fb": 20.0}
    assert inter["interaction_effect_m3"] == pytest.approx(25.0 - 30.0)
    cf_a = next(c for c in doc["counterfactuals"] if c["factor"] == "fa")
    assert cf_a["downstream_worsened_nodes"] == ["y"]
    assert cf_a["fraction_decreased"] == 1.0 and cf_a["fraction_downstream_worsened"] == 1.0
