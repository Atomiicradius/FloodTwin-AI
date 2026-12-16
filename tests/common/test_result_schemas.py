from __future__ import annotations

import copy
import json

import numpy as np
import pytest

from floodtwin.common.result_schemas import (
    compute_break_even,
    validate_ensemble_summary,
    validate_gnn_benchmark,
)
from floodtwin.common.validate import main, validate_all

HEADER = dict(
    schema_version=1,
    exp_class="B_synthetic",
    catchment_id="domlur_a25_b13",
    network_version="686ff654f522c87f",
    model_version="model-v0",
    seed=4242,
)


def _interval(m=10.0):
    return dict(median=m, p05=m - 4, p95=m + 5, envelope_min=m - 6, envelope_max=m + 9)


def ensemble():
    return dict(
        HEADER,
        ensemble_id="ens_001",
        event_id="20260101_domlur_syn_mod",
        n_scenarios=3,
        interval_pct=[5, 95],
        run_ids=[
            "20261213T070752Z_c3face93",
            "20261213T070753Z_353009f0",
            "20261213T070754Z_c3face93",
        ],
        outputs=[
            dict(
                name="total_flood_volume_m3",
                unit="m3",
                scope="total",
                n=3,
                fraction_flooded=1.0,
                **_interval(),
            ),
            dict(
                name="flood_volume_m3", unit="m3", scope="node", node_id="N1", n=3, **_interval(2.0)
            ),
        ],
        counterfactuals=[
            dict(
                modification=dict(kind="capacity_factor", target="S341_0", value=2.0),
                n=3,
                delta_flood_m3=_interval(5.0),
                fraction_decreased=1.0,
                fraction_downstream_worsened=1.0,
                downstream_worsened_nodes=["N786688_1434261"],
            )
        ],
        interactions=[
            dict(
                factors=["a", "b"],
                design="full_factorial",
                individual_effects_m3={"a": 3.0, "b": 4.0},
                combined_effect_m3=10.0,
                interaction_effect_m3=3.0,
            )
        ],
        limitations=["3 scenarios only; envelope is a sampled envelope, not a bound"],
    )


def gnn():
    timing = dict(
        t_gen_setup_s=10.0,
        t_single_swmm_s=6.0,
        t_training_data_s=600.0,
        t_training_s=300.0,
        t_inference_s_per_scenario=0.01,
        t_verification_s=60.0,
    )
    return dict(
        HEADER,
        benchmark_id="gnn_001",
        final_claims_source="SWMM",
        targets=[
            dict(
                name="flood_volume_m3",
                unit="m3",
                mae=1.0,
                rmse=2.0,
                relative_error=0.1,
                n_test=50,
                split="heldout_event",
            )
        ],
        timing=timing,
        tested_n_range=[1, 5000],
        break_even_n=compute_break_even(timing),
        reverification=dict(n_sampled=20, agreement_fraction=0.9),
        hardware=dict(cpu="x", gpu=None),
        learning_curve=[dict(n_train=200, mae=3.0), dict(n_train=1000, mae=1.0)],
        limitations=["parameter changes only; topology fixed"],
    )


def test_valid_examples():
    assert validate_ensemble_summary(ensemble()) == []
    assert validate_gnn_benchmark(gnn()) == []


def mutate(base, **changes):
    d = copy.deepcopy(base)
    for k, v in changes.items():
        d[k] = v
    return d


@pytest.mark.parametrize(
    "changes, fragment",
    [
        (dict(exp_class="validation"), "exp_class"),
        (dict(seed=-1), "seed"),
        (dict(catchment_id="Domlur"), "slug"),
        (dict(event_id="syn"), "YYYYMMDD"),
        (dict(n_scenarios=0), "positive"),
        (dict(interval_pct=[95, 5]), "interval_pct"),
        (dict(run_ids=["20261213T070752Z_c3face93"]), "run_ids"),
        (dict(limitations=[]), "limitations"),
        (dict(outputs=[]), "outputs"),
        (dict(upper_bound_m3=5), "envelope"),
    ],
)
def test_ensemble_rejections(changes, fragment):
    assert fragment in " | ".join(validate_ensemble_summary(mutate(ensemble(), **changes)))


def test_ensemble_interval_and_scope_rules():
    d = ensemble()
    d["outputs"][0].update(median=100.0)  # median above p95
    d["outputs"][1].pop("node_id")
    d["outputs"][1]["n"] = 99
    d["outputs"][0]["fraction_flooded"] = 1.5
    text = " | ".join(validate_ensemble_summary(d))
    assert "envelope_min <= p05" in text and "node_id" in text and "n must be" in text
    assert "fraction_flooded" in text


def test_counterfactual_and_interaction_rules():
    d = ensemble()
    d["counterfactuals"][0].pop("downstream_worsened_nodes")
    d["counterfactuals"][0]["fraction_decreased"] = 2
    d["interactions"][0]["interaction_effect_m3"] = 0.0
    d["interactions"].append(
        dict(
            factors=list("abcdefg"),
            design="full_factorial",
            individual_effects_m3={},
            combined_effect_m3=0,
            interaction_effect_m3=0,
        )
    )
    text = " | ".join(validate_ensemble_summary(d))
    assert "downstream_worsened_nodes" in text and "fraction_decreased" in text
    assert "combined - sum" in text and "1..6 factors" in text and "keys must equal" in text


def test_missing_keys_reported():
    assert validate_ensemble_summary({}) != [] and validate_gnn_benchmark({}) != []
    d = ensemble()
    d.pop("outputs")
    assert any("missing 'outputs'" in p for p in validate_ensemble_summary(d))


def test_break_even_formula():
    t = gnn()["timing"]
    # fixed = 600+300+60-10 = 950 ; gain = 6 - 0.01 -> ceil(950/5.99) = 159
    assert compute_break_even(t) == 159
    assert compute_break_even(dict(t, t_inference_s_per_scenario=7.0)) is None
    assert compute_break_even(dict(t, t_training_data_s=0, t_training_s=0, t_verification_s=0)) == 1


def test_gnn_break_even_must_match_timings():
    d = gnn()
    d["break_even_n"] = 5
    assert "disagrees with the timings" in " | ".join(validate_gnn_benchmark(d))


def test_gnn_break_even_outside_range_needs_note():
    d = gnn()
    d["tested_n_range"] = [1, 100]  # break-even 159 lies outside the tested range
    d["break_even_n"] = None
    assert "break_even_note" in " | ".join(validate_gnn_benchmark(d))
    d["break_even_note"] = "No break-even in tested range [1, 100]"
    assert validate_gnn_benchmark(d) == []


@pytest.mark.parametrize(
    "mut, fragment",
    [
        (lambda d: d.update(final_claims_source="GNN"), "P9"),
        (lambda d: d["targets"][0].update(split="random"), "random split"),
        (lambda d: d["targets"][0].update(split="weird"), "split"),
        (lambda d: d["targets"][0].update(mae=3.0, rmse=1.0), "rmse < mae"),
        (lambda d: d["targets"][0].update(mae=-1), "non-negative"),
        (lambda d: d["timing"].pop("t_training_s"), "t_training_s"),
        (lambda d: d["timing"].update(t_training_s=-5), "non-negative"),
        (lambda d: d.update(tested_n_range=[10, 1]), "tested_n_range"),
        (lambda d: d["reverification"].update(n_sampled=0), "re-run in SWMM"),
        (lambda d: d["reverification"].update(agreement_fraction=2), "agreement_fraction"),
        (lambda d: d.update(limitations=[]), "limitations"),
        (lambda d: d.update(targets=[]), "targets"),
        (lambda d: d.update(learning_curve=[{"n_train": "x"}]), "learning_curve"),
    ],
)
def test_gnn_rejections(mut, fragment):
    d = gnn()
    mut(d)
    assert fragment in " | ".join(validate_gnn_benchmark(d))


def test_cli_and_validate_all_find_result_files(tmp_path, capsys):
    f = tmp_path / "ensemble_summary.json"
    f.write_text(json.dumps(ensemble()))
    g = tmp_path / "gnn_benchmark.json"
    g.write_text(json.dumps(mutate(gnn(), final_claims_source="GNN")))
    assert main(["ensemble", str(f)]) == 0
    assert main(["gnn", str(g)]) == 1
    (tmp_path / "configs").mkdir()
    (tmp_path / "results" / "x").mkdir(parents=True)
    (tmp_path / "results" / "x" / "ensemble_summary.json").write_text(json.dumps(ensemble()))
    (tmp_path / "results" / "x" / "gnn_benchmark.json").write_text(json.dumps(gnn()))
    res = validate_all(tmp_path)
    assert (
        res["results/x/ensemble_summary.json"] == [] and res["results/x/gnn_benchmark.json"] == []
    )
    assert "P9" in capsys.readouterr().out


# --------------------------------------------------------------------- D-012 amendments, part A
def _v2(d):
    d["schema_version"] = 2
    for x in d["interactions"]:
        x["statistic"] = "mean"
    return d


def test_gnn_random_target_is_accepted_next_to_a_held_out_one():
    d = gnn()
    d["targets"].append(dict(d["targets"][0], split="random", n_test=200))
    assert validate_gnn_benchmark(d) == []
    d["targets"][0]["split"] = "heldout_param_region"
    assert validate_gnn_benchmark(d) == []


def test_gnn_rejected_when_every_target_is_random():
    d = gnn()
    d["targets"][0]["split"] = "random"
    d["targets"].append(dict(d["targets"][0], n_test=200))
    text = " | ".join(validate_gnn_benchmark(d))
    assert "every target uses a random split" in text


def test_version_1_files_stay_valid_without_a_statistic():
    d = ensemble()
    assert "statistic" not in d["interactions"][0] and validate_ensemble_summary(d) == []
    # Role C's v1 writer labelled its means in free text; that must keep validating
    d["interactions"][0]["statistic"] = "mean over members"
    assert validate_ensemble_summary(d) == []


def test_version_1_statistic_that_says_median_is_refused():
    d = ensemble()
    d["interactions"][0]["statistic"] = "median over members"
    assert "does not hold for medians" in " | ".join(validate_ensemble_summary(d))


def test_version_2_requires_a_statistic_from_the_enum():
    d = _v2(ensemble())
    assert validate_ensemble_summary(d) == []
    d["interactions"][0]["statistic"] = "single_member"
    assert validate_ensemble_summary(d) == []
    d["interactions"][0].pop("statistic")
    assert "requires statistic" in " | ".join(validate_ensemble_summary(d))
    for bad in ("median", "mean over members", 3):
        d["interactions"][0]["statistic"] = bad
        assert validate_ensemble_summary(d) != [], bad


@pytest.mark.parametrize("version", [0, 3, "2", True, 1.5, None])
def test_unknown_ensemble_schema_versions_are_refused(version):
    d = ensemble()
    d["schema_version"] = version
    assert "schema_version" in " | ".join(validate_ensemble_summary(d))


def test_downstream_per_member_counts_are_checked_against_the_other_fields():
    d = ensemble()
    c = d["counterfactuals"][0]
    c.update(downstream_worsened_counts=[1, 1, 1], downstream_flood_threshold_m3=1.0)
    assert validate_ensemble_summary(d) == []
    c["downstream_worsened_counts"] = [1, 0, 1]  # fraction_downstream_worsened is 1.0
    assert "share of members" in " | ".join(validate_ensemble_summary(d))
    c["downstream_worsened_counts"] = [1, 1]  # n is 3
    assert "one per member" in " | ".join(validate_ensemble_summary(d))
    c["downstream_worsened_counts"] = [3, 1, 1]  # only one node listed
    assert "only 1 are listed" in " | ".join(validate_ensemble_summary(d))
    c["downstream_worsened_counts"] = [0, 0, 0]
    assert "all counts are zero" in " | ".join(validate_ensemble_summary(d))
    c["downstream_worsened_nodes"] = []
    c["fraction_downstream_worsened"] = 0.0
    assert validate_ensemble_summary(d) == []
    c["downstream_worsened_counts"] = [1, 0, 0]
    assert "non-zero but downstream_worsened_nodes is empty" in " | ".join(
        validate_ensemble_summary(d)
    )
    c["downstream_worsened_counts"] = [-1, 0, 0]
    assert "non-negative integers" in " | ".join(validate_ensemble_summary(d))
    c.pop("downstream_worsened_counts")
    c["downstream_flood_threshold_m3"] = -1
    assert "downstream_flood_threshold_m3" in " | ".join(validate_ensemble_summary(d))


# --------------------------------------------------------------------- D-012 amendments, part B
def _brute_force(t, n_max=400_000):
    """Smallest N in [1, n_max] with T_GNN(N) < T_SWMM(N), straight from the definition."""
    n = np.arange(1, n_max + 1, dtype=float)
    t_swmm = t["t_gen_setup_s"] + n * t["t_single_swmm_s"]
    if "verify_fraction" in t:
        runs = np.maximum(t["verify_min_runs"], t["verify_fraction"] * n)
        verify = runs * t["t_single_swmm_s"]
    else:
        verify = t["t_verification_s"]
    t_gnn = (
        t["t_training_data_s"] + t["t_training_s"] + n * t["t_inference_s_per_scenario"] + verify
    )
    hit = np.nonzero(t_gnn < t_swmm)[0]
    return int(hit[0]) + 1 if hit.size else None


def _random_timing(rng, with_verify):
    t = dict(
        t_gen_setup_s=float(rng.uniform(0, 50)),
        t_single_swmm_s=float(rng.uniform(0.05, 10)),
        t_training_data_s=float(rng.uniform(0, 5000)),
        t_training_s=float(rng.uniform(0, 3000)),
        t_inference_s_per_scenario=float(rng.uniform(0, 0.05)),
    )
    if with_verify:
        t["verify_fraction"] = float(rng.uniform(0, 0.4))
        t["verify_min_runs"] = int(rng.integers(0, 200))
        t["t_verification_s"] = t["verify_min_runs"] * t["t_single_swmm_s"]
    else:
        t["t_verification_s"] = float(rng.uniform(0, 500))
    return t


@pytest.mark.parametrize("with_verify", [False, True])
def test_break_even_matches_brute_force(with_verify):
    rng = np.random.default_rng(20261216)
    for _ in range(300):
        t = _random_timing(rng, with_verify)
        expected = _brute_force(t)
        got = compute_break_even(t)
        # the solver may report a break-even beyond the brute-force horizon
        assert got == expected or (expected is None and (got is None or got > 400_000)), (t, got)


def test_break_even_is_strict_at_an_exact_tie():
    # T_GNN = 10 s flat, T_SWMM(N) = 2 N: they tie at N = 5, the GNN is strictly cheaper from N = 6
    t = dict(
        t_gen_setup_s=0.0,
        t_single_swmm_s=2.0,
        t_training_data_s=10.0,
        t_training_s=0.0,
        t_inference_s_per_scenario=0.0,
        t_verification_s=0.0,
    )
    assert 2.0 * 5 == 10.0
    assert compute_break_even(t) == 6 == _brute_force(t)


def test_break_even_piecewise_edges():
    base = dict(
        t_gen_setup_s=0.0,
        t_single_swmm_s=1.0,
        t_training_data_s=100.0,
        t_training_s=0.0,
        t_inference_s_per_scenario=0.0,
        verify_min_runs=10,
    )
    # re-verifying 90 % of the scenarios costs more per scenario than the GNN saves: it never wins
    slow = dict(base, t_inference_s_per_scenario=0.2, verify_fraction=0.9, t_verification_s=10.0)
    assert compute_break_even(slow) is None and _brute_force(slow) is None
    # fraction 0 behaves like a constant cost
    assert compute_break_even(dict(base, verify_fraction=0.0, t_verification_s=10.0)) == 111
    # no minimum: verification is proportional to N from the start
    assert (
        compute_break_even(dict(base, verify_fraction=0.5, verify_min_runs=0, t_verification_s=0.0))
        == 201
    )


def test_why_role_c_and_the_old_formula_differ():
    """Role C's report (reports/05_gnn_benchmark.md, n_train = 1,600) shows N* = 2,333; the schema v1
    formula gave 2,307. Inputs below are the report's rounded figures, so the numbers here are
    2,305 and 2,332 (the report carries more digits); the 26-27 scenario gap is the point.

    v1 holds verification at a constant verify_min = 20 SWMM runs. Role C re-runs 2 % of the scenarios
    (at least 20). The break-even lies above N_k = 20 / 0.02 = 1,000, so past N_k the 2 % share (about
    47 runs at N = 2,332) is larger than 20 and the GNN needs about (47 - 20) more scenarios to pay back.
    """
    t = dict(
        t_gen_setup_s=0.0,
        t_single_swmm_s=0.56,
        t_training_data_s=1007.0,
        t_training_s=272.0,
        t_inference_s_per_scenario=0.000175,
        t_verification_s=20 * 0.56,
    )
    constant = compute_break_even(t)
    scaled = compute_break_even(dict(t, verify_fraction=0.02, verify_min_runs=20))
    assert (constant, scaled) == (2305, 2332)
    assert 20 / 0.02 < constant < scaled  # both lie beyond the kink, so the 2 % share bites
    assert 25 <= scaled - constant <= 28
    assert constant == _brute_force(t) and scaled == _brute_force(
        dict(t, verify_fraction=0.02, verify_min_runs=20)
    )


def test_gnn_verification_keys_are_validated_and_files_without_them_unchanged():
    d = gnn()
    assert validate_gnn_benchmark(d) == []  # no new keys: as before
    tm = d["timing"]
    tm.update(verify_fraction=0.5, verify_min_runs=10)  # 10 runs * 6 s = 60 s = t_verification_s
    d["break_even_n"] = compute_break_even(tm)
    d["tested_n_range"] = [1, 100000]
    assert validate_gnn_benchmark(d) == []
    assert d["break_even_n"] != compute_break_even(
        {k: v for k, v in tm.items() if k not in ("verify_fraction", "verify_min_runs")}
    )
    d2 = copy.deepcopy(d)
    d2["timing"].pop("verify_min_runs")
    assert "give both" in " | ".join(validate_gnn_benchmark(d2))
    d3 = copy.deepcopy(d)
    d3["timing"]["verify_fraction"] = 1.0
    assert "verify_fraction" in " | ".join(validate_gnn_benchmark(d3))
    d4 = copy.deepcopy(d)
    d4["timing"]["verify_min_runs"] = 2.5
    assert "verify_min_runs" in " | ".join(validate_gnn_benchmark(d4))
    d5 = copy.deepcopy(d)
    d5["timing"]["t_verification_s"] = 5.0  # disagrees with verify_min_runs * t_single_swmm_s
    assert "must equal verify_min_runs" in " | ".join(validate_gnn_benchmark(d5))
    d6 = copy.deepcopy(d)
    d6["break_even_n"] = compute_break_even(d6["timing"]) + 1
    assert "disagrees with the timings" in " | ".join(validate_gnn_benchmark(d6))
