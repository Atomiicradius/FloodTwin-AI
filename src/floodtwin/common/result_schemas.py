"""Validators for the result schemas proposed in D-008: ensemble summary and GNN benchmark.

Both are JSON files written by Role C and read by Role D (API, dashboard). Field lists are in
``context/data-and-contracts.md`` 6.7 and 6.8. Like the other validators, each function returns a
list of problems (empty = valid). The rules encode the project principles:

* P11: every result carries ``exp_class``.
* P13: intervals are *scenario envelopes* (``interval_pct``, ``envelope_min/max``), never "bounds".
* P4/P9: counts and fractions are reported only if computed; the GNN never supplies final numbers.
* P10: a GNN benchmark must report runtime, error, training cost and break-even (or "none in range"),
  and the reported break-even must agree with the reported timings.
"""

from __future__ import annotations

import math
from typing import Any

from floodtwin.common.ids import is_catchment_id, is_event_id
from floodtwin.common.vocab import EXP_CLASS_VALUES

# Version stamped by Role C's writers (they import these constants). It stays 1 until a writer emits the
# v2 fields; version 2 is opt-in: ``interactions[].statistic`` becomes required (D-012).
ENSEMBLE_SCHEMA_VERSION = 1
ENSEMBLE_SCHEMA_VERSIONS = (1, 2)
ENSEMBLE_STATISTIC_REQUIRED_FROM = 2
GNN_SCHEMA_VERSION = 1

OUTPUT_SCOPES = frozenset({"total", "node", "downstream"})
FACTORIAL_DESIGNS = frozenset({"full_factorial", "shapley_permutation"})
# The identity ``interaction = combined - sum(individual)`` holds for means over members and for a single
# member, not for medians (a median of differences is not the difference of medians).
INTERACTION_STATISTICS = frozenset({"mean", "single_member"})
SPLIT_KINDS = frozenset({"random", "heldout_event", "heldout_param_region"})
TIMING_KEYS = (
    "t_gen_setup_s",
    "t_single_swmm_s",
    "t_training_data_s",
    "t_training_s",
    "t_inference_s_per_scenario",
    "t_verification_s",
)
# Optional: verification that grows with N, T_verification(N) = max(verify_min_runs, verify_fraction * N)
# * t_single_swmm_s (P9: a share of GNN-screened scenarios is re-run in SWMM). Both keys or neither.
VERIFY_KEYS = ("verify_fraction", "verify_min_runs")
NO_BREAK_EVEN_PHRASE = "no break-even in tested range"


def _num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _need(d: dict[str, Any], keys: tuple[str, ...], where: str) -> list[str]:
    return [f"{where}: missing {k!r}" for k in keys if k not in d]


def _header(d: dict[str, Any]) -> list[str]:
    p = _need(
        d,
        ("schema_version", "exp_class", "catchment_id", "network_version", "model_version", "seed"),
        "header",
    )
    if p:
        return p
    if d["exp_class"] not in EXP_CLASS_VALUES:
        p.append(f"exp_class {d['exp_class']!r} not in {sorted(EXP_CLASS_VALUES)}")
    if not is_catchment_id(str(d["catchment_id"])):
        p.append(f"catchment_id {d['catchment_id']!r} is not a lowercase slug")
    if isinstance(d["seed"], bool) or not isinstance(d["seed"], int) or d["seed"] < 0:
        p.append("seed must be a non-negative integer")
    return p


# ---------------------------------------------------------------------------------- ensemble
def _check_interval(o: dict[str, Any], where: str) -> list[str]:
    keys = ("median", "p05", "p95", "envelope_min", "envelope_max")
    miss = _need(o, keys, where)
    if miss:
        return miss
    if not all(_num(o[k]) for k in keys):
        return [f"{where}: median, p05, p95, envelope_min and envelope_max must be finite numbers"]
    if not (o["envelope_min"] <= o["p05"] <= o["median"] <= o["p95"] <= o["envelope_max"]):
        return [f"{where}: need envelope_min <= p05 <= median <= p95 <= envelope_max"]
    return []


def _check_statistic(x: dict[str, Any], version: int, where: str) -> list[str]:
    """``interactions[].statistic``: required from schema_version 2; for version 1 a mean is assumed.

    Version 1 files may carry a free-text label (Role C wrote ``"mean over members"``); it is only
    refused if it says median, because the sum identity does not hold for medians.
    """
    if "statistic" not in x:
        if version >= ENSEMBLE_STATISTIC_REQUIRED_FROM:
            return [
                f"{where}: schema_version {version} requires statistic, one of "
                f"{sorted(INTERACTION_STATISTICS)}"
            ]
        return []  # version 1: a mean over members is assumed
    stat = x["statistic"]
    if not isinstance(stat, str):
        return [f"{where}: statistic must be a string"]
    if version >= ENSEMBLE_STATISTIC_REQUIRED_FROM:
        if stat not in INTERACTION_STATISTICS:
            return [f"{where}: statistic {stat!r} not in {sorted(INTERACTION_STATISTICS)}"]
        return []
    if "median" in stat.lower():
        return [
            f"{where}: statistic {stat!r}: combined - sum(individual) does not hold for medians; "
            "report means over members or a single member"
        ]
    return []


def _check_downstream(c: dict[str, Any], where: str) -> list[str]:
    """Optional per-member detail for ``downstream_worsened_nodes`` (data-and-contracts.md 6.7).

    ``downstream_worsened_counts`` has one entry per ensemble member: how many nodes outside the
    factor's target worsened in that member. ``downstream_flood_threshold_m3`` is the rise that counts
    as worse.
    """
    problems: list[str] = []
    if "downstream_flood_threshold_m3" in c and not (
        _num(c["downstream_flood_threshold_m3"]) and c["downstream_flood_threshold_m3"] >= 0
    ):
        problems.append(f"{where}: downstream_flood_threshold_m3 must be a non-negative number")
    if "downstream_worsened_counts" not in c:
        return problems
    counts = c["downstream_worsened_counts"]
    n = c["n"]
    if not (
        isinstance(counts, list)
        and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in counts)
    ):
        return problems + [
            f"{where}: downstream_worsened_counts must be a list of non-negative integers"
        ]
    if isinstance(n, int) and len(counts) != n:
        problems.append(
            f"{where}: downstream_worsened_counts has {len(counts)} entries but n is {n} (one per member)"
        )
    nodes = c.get("downstream_worsened_nodes", [])
    if isinstance(nodes, list) and counts:
        if not nodes and any(counts):
            problems.append(f"{where}: counts are non-zero but downstream_worsened_nodes is empty")
        if nodes and not any(counts):
            problems.append(
                f"{where}: downstream_worsened_nodes is not empty but all counts are zero"
            )
        if nodes and max(counts) > len(nodes):
            problems.append(
                f"{where}: a member worsens {max(counts)} nodes but only {len(nodes)} are listed"
            )
    frac = c.get("fraction_downstream_worsened")
    if (
        isinstance(frac, (int, float))
        and not isinstance(frac, bool)
        and counts
        and abs(frac - sum(1 for v in counts if v) / len(counts)) > 1e-9
    ):
        problems.append(
            f"{where}: fraction_downstream_worsened must equal the share of members with a non-zero count"
        )
    return problems


def validate_ensemble_summary(d: dict[str, Any]) -> list[str]:
    """Validate an ``ensemble_summary.json`` (data-and-contracts.md 6.7)."""
    problems = _header(d)
    if problems:
        return problems
    problems += _need(
        d,
        ("ensemble_id", "event_id", "n_scenarios", "interval_pct", "outputs", "limitations"),
        "ensemble",
    )
    if problems:
        return problems
    if not is_event_id(str(d["event_id"])):
        problems.append(f"event_id {d['event_id']!r} must look like YYYYMMDD_<slug>")
    version = d["schema_version"]
    if isinstance(version, bool) or version not in ENSEMBLE_SCHEMA_VERSIONS:
        problems.append(
            f"schema_version {version!r} not in {list(ENSEMBLE_SCHEMA_VERSIONS)} for an ensemble summary"
        )
        version = ENSEMBLE_SCHEMA_VERSION
    n = d["n_scenarios"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        problems.append("n_scenarios must be a positive integer")
        return problems
    ip = d["interval_pct"]
    if not (
        isinstance(ip, list)
        and len(ip) == 2
        and all(_num(v) for v in ip)
        and 0 <= ip[0] < ip[1] <= 100
    ):
        problems.append("interval_pct must be [low, high] percentiles with 0 <= low < high <= 100")
    if "run_ids" in d and len(d["run_ids"]) != n:
        problems.append(f"run_ids has {len(d['run_ids'])} entries but n_scenarios is {n}")
    if not d["limitations"]:
        problems.append("limitations must not be empty (state what the ensemble does not cover)")
    for text in ("bound",):
        for key in d:
            if text in key.lower():
                problems.append(f"field {key!r}: use 'envelope', not 'bound' (P13)")
    if not d["outputs"]:
        problems.append("outputs must not be empty")
    for i, o in enumerate(d["outputs"]):
        w = f"outputs[{i}]"
        miss = _need(o, ("name", "unit", "scope", "n"), w)
        if miss:
            problems += miss
            continue
        if o["scope"] not in OUTPUT_SCOPES:
            problems.append(f"{w}: scope {o['scope']!r} not in {sorted(OUTPUT_SCOPES)}")
        if o["scope"] != "total" and not o.get("node_id"):
            problems.append(f"{w}: node/downstream scope needs node_id")
        if not isinstance(o["n"], int) or not 1 <= o["n"] <= n:
            problems.append(f"{w}: n must be an integer in [1, n_scenarios={n}]")
        problems += _check_interval(o, w)
        if "fraction_flooded" in o and not (
            _num(o["fraction_flooded"]) and 0 <= o["fraction_flooded"] <= 1
        ):
            problems.append(f"{w}: fraction_flooded must be in [0, 1]")
    for i, c in enumerate(d.get("counterfactuals", [])):
        w = f"counterfactuals[{i}]"
        miss = _need(c, ("modification", "n", "delta_flood_m3"), w)
        if miss:
            problems += miss
            continue
        problems += _check_interval(c["delta_flood_m3"], f"{w}.delta_flood_m3")
        for k in ("fraction_decreased", "fraction_downstream_worsened"):
            if k in c and not (_num(c[k]) and 0 <= c[k] <= 1):
                problems.append(f"{w}: {k} must be in [0, 1]")
        if "downstream_worsened_nodes" not in c:
            problems.append(
                f"{w}: report downstream_worsened_nodes (restoring capacity can worsen downstream, P13)"
            )
        problems += _check_downstream(c, w)
    for i, x in enumerate(d.get("interactions", [])):
        w = f"interactions[{i}]"
        miss = _need(
            x,
            (
                "factors",
                "design",
                "individual_effects_m3",
                "combined_effect_m3",
                "interaction_effect_m3",
            ),
            w,
        )
        if miss:
            problems += miss
            continue
        if x["design"] not in FACTORIAL_DESIGNS:
            problems.append(f"{w}: design {x['design']!r} not in {sorted(FACTORIAL_DESIGNS)}")
        if x["design"] == "full_factorial" and not 1 <= len(x["factors"]) <= 6:
            problems.append(
                f"{w}: full_factorial is for 1..6 factors; use shapley_permutation above 6"
            )
        problems += _check_statistic(x, version, w)
        if set(x["individual_effects_m3"]) != set(x["factors"]):
            problems.append(f"{w}: individual_effects_m3 keys must equal factors")
        elif x["design"] == "full_factorial":
            expect = x["combined_effect_m3"] - sum(x["individual_effects_m3"].values())
            if abs(expect - x["interaction_effect_m3"]) > 1e-6 * max(1.0, abs(expect)):
                problems.append(f"{w}: interaction_effect_m3 must equal combined - sum(individual)")
    return problems


# ---------------------------------------------------------------------------------- GNN benchmark
def _verification_cost(timing: dict[str, float]) -> tuple[float, float]:
    """``(fixed_s, per_scenario_s)``: ``T_verification(N) = max(fixed_s, per_scenario_s * N)``."""
    t = timing["t_single_swmm_s"]
    if any(k in timing for k in VERIFY_KEYS):
        return timing["verify_min_runs"] * t, timing["verify_fraction"] * t
    return timing["t_verification_s"], 0.0


def compute_break_even(timing: dict[str, float]) -> int | None:
    """Smallest integer ``N >= 1`` with ``T_GNN(N) < T_SWMM(N)`` (project-context 21), else ``None``.

    ``T_SWMM(N) = t_gen_setup + N * t_single_swmm`` and
    ``T_GNN(N) = t_training_data + t_training + N * t_inference + T_verification(N)``.

    Without ``verify_fraction`` / ``verify_min_runs`` the verification cost is the constant
    ``t_verification_s``. With them it is ``max(verify_min_runs, verify_fraction * N) * t_single_swmm``,
    so ``D(N) = T_SWMM - T_GNN`` is piecewise linear with a kink at ``N_k = verify_min_runs /
    verify_fraction``; each piece is solved exactly (same logic as ``floodtwin.gnn.benchmark``, copied
    because ``common`` must not import ``gnn``). ``None`` means no break-even exists.
    """
    t = timing["t_single_swmm_s"]
    slope1 = t - timing["t_inference_s_per_scenario"]
    if slope1 <= 0:
        return None  # inference is not cheaper than a SWMM run: never
    base = timing["t_training_data_s"] + timing["t_training_s"]
    setup = timing["t_gen_setup_s"]
    v_fixed, v_per = _verification_cost(timing)
    n_k = v_fixed / v_per if v_per > 0 else math.inf
    # piece 1, N <= N_k: verification is the constant v_fixed
    n1 = max(1, math.floor((base + v_fixed - setup) / slope1) + 1)
    if n1 <= n_k:
        return n1
    # piece 2, N > N_k: verification grows as v_per * N
    slope2 = slope1 - v_per
    if slope2 <= 0:
        return None
    return max(1, math.floor((base - setup) / slope2) + 1, math.floor(n_k) + 1)


def _check_verification(tm: dict[str, Any]) -> list[str]:
    """The optional ``verify_fraction`` / ``verify_min_runs`` keys of ``timing`` (both or neither)."""
    present = [k for k in VERIFY_KEYS if k in tm]
    if not present:
        return []
    if len(present) != len(VERIFY_KEYS):
        return [f"timing: give both {list(VERIFY_KEYS)} or neither"]
    frac, runs = tm["verify_fraction"], tm["verify_min_runs"]
    problems = []
    if not (_num(frac) and 0 <= frac < 1):
        problems.append("timing.verify_fraction must be a number in [0, 1)")
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 0:
        problems.append("timing.verify_min_runs must be a non-negative integer")
    if not problems and _num(tm.get("t_verification_s")) and _num(tm.get("t_single_swmm_s")):
        expect = runs * tm["t_single_swmm_s"]
        if abs(tm["t_verification_s"] - expect) > 1e-6 * max(1.0, abs(expect)):
            problems.append(
                "timing.t_verification_s must equal verify_min_runs * t_single_swmm_s "
                f"(the cost at the smallest N; expected {expect!r})"
            )
    return problems


def validate_gnn_benchmark(d: dict[str, Any]) -> list[str]:
    """Validate a ``gnn_benchmark.json`` (data-and-contracts.md 6.8)."""
    problems = _header(d)
    if problems:
        return problems
    problems += _need(
        d,
        (
            "benchmark_id",
            "final_claims_source",
            "targets",
            "timing",
            "tested_n_range",
            "break_even_n",
            "reverification",
            "hardware",
            "limitations",
        ),
        "benchmark",
    )
    if problems:
        return problems
    if d["final_claims_source"] != "SWMM":
        problems.append(
            "final_claims_source must be 'SWMM': the GNN never supplies final numbers (P9)"
        )
    if not d["targets"]:
        problems.append("targets must not be empty")
    for i, t in enumerate(d["targets"]):
        w = f"targets[{i}]"
        miss = _need(t, ("name", "unit", "mae", "rmse", "relative_error", "n_test", "split"), w)
        if miss:
            problems += miss
            continue
        if t["split"] not in SPLIT_KINDS:
            problems.append(f"{w}: split {t['split']!r} not in {sorted(SPLIT_KINDS)}")
        for k in ("mae", "rmse", "relative_error"):
            if not (_num(t[k]) and t[k] >= 0):
                problems.append(f"{w}: {k} must be a non-negative number")
        if _num(t["mae"]) and _num(t["rmse"]) and t["rmse"] + 1e-12 < t["mae"]:
            problems.append(f"{w}: rmse < mae is impossible")
    if d["targets"] and all(
        isinstance(t, dict) and t.get("split") == "random" for t in d["targets"]
    ):
        problems.append(
            "every target uses a random split; a random split alone is not enough, also report a "
            "held-out event or parameter region (extrapolation must be tested, P10)"
        )
    tm = d["timing"]
    miss = _need(tm, TIMING_KEYS, "timing")
    problems += miss
    if not miss:
        bad = [k for k in TIMING_KEYS if not (_num(tm[k]) and tm[k] >= 0)]
        if bad:
            problems.append(f"timing: {bad} must be non-negative numbers (seconds)")
        else:
            vprob = _check_verification(tm)
            problems += vprob
            lo_hi = d["tested_n_range"]
            if not (
                isinstance(lo_hi, list)
                and len(lo_hi) == 2
                and all(isinstance(v, int) for v in lo_hi)
                and 1 <= lo_hi[0] <= lo_hi[1]
            ):
                problems.append(
                    "tested_n_range must be [min_n, max_n] integers with 1 <= min_n <= max_n"
                )
            elif not vprob:
                expected = compute_break_even(tm)
                if expected is not None and expected > lo_hi[1]:
                    expected = None  # break-even exists but lies outside the tested range
                reported = d["break_even_n"]
                if reported != expected:
                    problems.append(
                        f"break_even_n {reported!r} disagrees with the timings (expected {expected!r}; "
                        "formulas in technical-specs 5.9)"
                    )
                if (
                    reported is None
                    and NO_BREAK_EVEN_PHRASE not in str(d.get("break_even_note", "")).lower()
                ):
                    problems.append(
                        f"break_even_n is null: set break_even_note to include {NO_BREAK_EVEN_PHRASE!r}"
                    )
    rv = d["reverification"]
    miss = _need(rv, ("n_sampled", "agreement_fraction"), "reverification")
    problems += miss
    if not miss:
        if not (isinstance(rv["n_sampled"], int) and rv["n_sampled"] >= 1):
            problems.append(
                "reverification.n_sampled must be a positive integer (GNN-screened scenarios must be re-run in SWMM)"
            )
        if not (_num(rv["agreement_fraction"]) and 0 <= rv["agreement_fraction"] <= 1):
            problems.append("reverification.agreement_fraction must be in [0, 1]")
    if not d["limitations"]:
        problems.append("limitations must not be empty")
    for i, pt in enumerate(d.get("learning_curve", [])):
        if not (isinstance(pt.get("n_train"), int) and _num(pt.get("mae"))):
            problems.append(f"learning_curve[{i}]: needs integer n_train and numeric mae")
    return problems
