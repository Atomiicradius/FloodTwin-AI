"""Class A unit tests for the Role C scenario generator (floodtwin.uncertainty)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
import yaml

from floodtwin.common import Modification, ScenarioSpec
from floodtwin.swmm.params import ParameterRange, load_parameter_ranges, sample_lhs
from floodtwin.swmm.rainfall import EventMeta, load_events_config
from floodtwin.uncertainty import (
    GeneratorConfig,
    derive_seeds,
    generate_scenarios,
    sample_parameters,
    to_parameter_values,
    unit_design,
)
from floodtwin.uncertainty.generate import main as generate_main

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
T1 = datetime(2026, 1, 1, 6, tzinfo=timezone.utc)


def _pr(name: str, lo: float, hi: float, dist: str = "uniform") -> ParameterRange:
    return ParameterRange(name, "m", lo, hi, dist, "ASSUMED", "test range", "all")


RANGES = {
    "a": _pr("a", 0.0, 1.0),
    "b": _pr("b", 10.0, 20.0),
    "c": _pr("c", 0.1, 100.0, "loguniform"),
}


def _ev(
    event_id: str,
    exp_class: str = "B_synthetic",
    role: str = "synthetic",
    rain: bool = True,
    catchment: str = "toy",
) -> EventMeta:
    return EventMeta(event_id, catchment, exp_class, role, T0, T1, 15, rain)


EVENTS = {
    "syn1": _ev("syn1"),
    "syn2": _ev("syn2"),
    "cal": _ev("cal", "C_historical", "calibration"),
    "ho": _ev("ho", "C_historical", "heldout"),
    "norain": _ev("norain", "C_historical", "calibration", rain=False),
}


def _cfg(**over) -> GeneratorConfig:
    base = {
        "exp_id": "t1",
        "exp_class": "B_synthetic",
        "catchment_id": "toy",
        "event_ids": ("syn1",),
        "method": "lhs",
        "n_samples": 8,
        "seed": 7,
        "model_version": "role_b_v1",
        "network_version": "0123456789abcdef",
    }
    base.update(over)
    return GeneratorConfig(**base)


# --- sampling -----------------------------------------------------------------------------


@pytest.mark.parametrize("method,n", [("lhs", 10), ("random", 10), ("sobol", 16)])
def test_unit_design_shape_range_and_reproducible(method: str, n: int) -> None:
    a = unit_design(method, n, 3, seed=1)
    b = unit_design(method, n, 3, seed=1)
    c = unit_design(method, n, 3, seed=2)
    assert a.shape == (n, 3)
    assert np.all((a >= 0) & (a < 1))
    np.testing.assert_array_equal(a, b)
    assert not np.array_equal(a, c)


def test_lhs_is_stratified() -> None:
    """Each of the n equal bins in every dimension holds exactly one LHS point."""
    u = unit_design("lhs", 20, 4, seed=3)
    for j in range(4):
        assert sorted(np.floor(u[:, j] * 20).astype(int)) == list(range(20))


def test_sobol_requires_power_of_two() -> None:
    with pytest.raises(ValueError, match="power of two"):
        unit_design("sobol", 10, 2, seed=0)


def test_saltelli_row_count() -> None:
    assert unit_design("saltelli", 8, 3, seed=0).shape == (8 * (2 * 3 + 2), 3)


def test_unknown_method_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown sampling method"):
        unit_design("grid", 4, 2, seed=0)


def test_inverse_cdf_uniform_and_loguniform() -> None:
    u = np.array([[0.0, 0.0], [0.5, 0.5], [0.999999, 0.999999]])
    v = to_parameter_values(u, ["b", "c"], RANGES)
    np.testing.assert_allclose(v[:, 0], [10.0, 15.0, 20.0], atol=1e-4)
    np.testing.assert_allclose(v[:, 1], [0.1, np.sqrt(0.1 * 100.0), 100.0], rtol=1e-4)


def test_unsupported_distribution_is_an_error_not_uniform() -> None:
    ranges = {"t": _pr("t", 0.0, 1.0, "triangular")}
    with pytest.raises(ValueError, match="not supported"):
        to_parameter_values(np.array([[0.5]]), ["t"], ranges)


def test_matches_role_b_sample_lhs_for_uniform_ranges() -> None:
    """Same seed + uniform ranges -> identical values to Role B's sample_lhs."""
    ranges = load_parameter_ranges()
    names = ["blockage_fraction", "conduit_manning_n", "rainfall_scale"]
    ours = sample_parameters(_cfg(vary=tuple(names), n_samples=12, seed=11), ranges)[1]
    theirs = sample_lhs(ranges, 12, seed=11, param_names=names)
    for x, y in zip(ours, theirs, strict=False):
        assert x.keys() == y.keys()
        for k in x:
            assert x[k] == pytest.approx(y[k], abs=1e-12)


# --- generator ----------------------------------------------------------------------------


def test_generation_is_reproducible_and_seed_sensitive() -> None:
    a = generate_scenarios(_cfg(), RANGES, EVENTS, "0123456789abcdef")
    b = generate_scenarios(_cfg(), RANGES, EVENTS, "0123456789abcdef")
    c = generate_scenarios(_cfg(seed=8), RANGES, EVENTS, "0123456789abcdef")
    assert [s.to_dict() for s in a] == [s.to_dict() for s in b]
    assert [s.params for s in a] != [s.params for s in c]


def test_paired_design_across_events_and_unique_ids() -> None:
    specs = generate_scenarios(_cfg(event_ids=("syn1", "syn2")), RANGES, EVENTS, "x" * 16)
    assert len(specs) == 16
    assert len({s.scenario_id for s in specs}) == 16
    for first, second in zip(specs[0::2], specs[1::2], strict=False):
        assert (first.event_id, second.event_id) == ("syn1", "syn2")
        assert first.params == second.params and first.seed == second.seed


def test_fixed_and_midpoint_parameters() -> None:
    specs = generate_scenarios(_cfg(vary=("a",), fixed={"b": 12.5}), RANGES, EVENTS, "x" * 16)
    for s in specs:
        assert s.params["b"] == 12.5
        assert s.params["c"] == pytest.approx(RANGES["c"].midpoint)
        assert 0.0 <= s.params["a"] < 1.0


def test_fixed_value_outside_range_rejected() -> None:
    with pytest.raises(ValueError, match="outside configured range"):
        generate_scenarios(_cfg(vary=("a",), fixed={"b": 99.0}), RANGES, EVENTS, "x" * 16)


def test_all_samples_inside_ranges() -> None:
    for s in generate_scenarios(_cfg(n_samples=64), RANGES, EVENTS, "x" * 16):
        for name, pr in RANGES.items():
            assert pr.min_val <= s.params[name] <= pr.max_val


def test_derived_seeds_distinct_and_stable() -> None:
    seeds = derive_seeds(123, 500)
    assert len(set(seeds)) == 500
    assert seeds == derive_seeds(123, 500)


@pytest.mark.parametrize(
    "over,msg",
    [
        ({"event_ids": ("cal",)}, "P11"),
        ({"exp_class": "C_historical", "event_ids": ("ho",)}, "held-out"),
        ({"exp_class": "C_historical", "event_ids": ("norain",)}, "no rainfall"),
        ({"event_ids": ("missing",)}, "not in"),
    ],
)
def test_event_guards(over: dict, msg: str) -> None:
    with pytest.raises(ValueError, match=msg):
        generate_scenarios(_cfg(**over), RANGES, EVENTS, "x" * 16)


def test_heldout_allowed_only_when_explicit() -> None:
    specs = generate_scenarios(
        _cfg(exp_class="C_historical", event_ids=("ho",), allow_heldout=True),
        RANGES,
        EVENTS,
        "x" * 16,
    )
    assert specs and all(s.event_id == "ho" for s in specs)


def test_fixed_topology_rejects_connection_changes() -> None:
    mods = (Modification("connection", "global", True),)
    with pytest.raises(ValueError, match="fixed_topology"):
        generate_scenarios(_cfg(modifications=mods), RANGES, EVENTS, "x" * 16)
    ok = generate_scenarios(
        _cfg(modifications=mods, fixed_topology=False), RANGES, EVENTS, "x" * 16
    )
    assert ok[0].modifications == list(mods)


def test_config_rejects_unknown_keys_and_overlap() -> None:
    with pytest.raises(ValueError, match="unknown generator config keys"):
        GeneratorConfig.from_dict({"exp_id": "x", "n_sample": 3})
    with pytest.raises(ValueError, match="both varied and fixed"):
        _cfg(vary=("a",), fixed={"a": 0.5})


# --- CLI / files --------------------------------------------------------------------------


def test_cli_writes_loadable_specs_index_and_manifest(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "generator": {
                    "exp_id": "cli_test",
                    "exp_class": "B_synthetic",
                    "catchment_id": "domlur_a25_b13",
                    "event_ids": ["20260101_domlur_syn_mod"],
                    "method": "sobol",
                    "n_samples": 4,
                    "seed": 5,
                    "model_version": "role_b_v1",
                    "network_version": "686ff654f522c87f",
                    "vary": ["rainfall_scale", "blockage_fraction"],
                }
            }
        ),
        encoding="utf-8",
    )
    assert generate_main(["--config", str(cfg_path), "--results-dir", str(tmp_path / "res")]) == 0

    out = tmp_path / "res" / "cli_test" / "scenarios"
    files = sorted((out / "specs").glob("*.yaml"))
    assert len(files) == 4
    spec = ScenarioSpec.from_yaml(files[0])
    assert spec.exp_class == "B_synthetic" and spec.network_version == "686ff654f522c87f"
    assert (out / "scenarios.csv").read_text(encoding="utf-8").count("\n") == 5
    manifest = yaml.safe_load((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["n_scenarios"] == 4 and manifest["seed"] == 5
    assert manifest["varied_parameters"] == ["blockage_fraction", "rainfall_scale"]

    with pytest.raises(FileExistsError):  # never mix old and new scenario sets
        generate_main(["--config", str(cfg_path), "--results-dir", str(tmp_path / "res")])


def test_real_events_file_guards() -> None:
    """The committed events.yaml: synthetic events pass, held-out historical one is refused."""
    events = load_events_config()
    ranges = load_parameter_ranges()
    ok = generate_scenarios(
        _cfg(catchment_id="domlur_a25_b13", event_ids=("20260101_domlur_syn_mod",)),
        ranges,
        events,
        "x" * 16,
    )
    assert len(ok) == 8
    with pytest.raises(ValueError):
        generate_scenarios(
            _cfg(
                exp_class="C_historical",
                catchment_id="domlur_a25_b13",
                event_ids=("20261005_bengaluru",),
            ),
            ranges,
            events,
            "x" * 16,
        )
