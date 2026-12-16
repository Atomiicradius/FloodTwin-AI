from __future__ import annotations

import copy
import json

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
