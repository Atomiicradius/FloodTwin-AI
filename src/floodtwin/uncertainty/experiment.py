"""Run a whole Role C experiment from one config file.

    PYTHONPATH=src python -m floodtwin.uncertainty.experiment --config experiments/<exp_id>/config.yaml

The config has three blocks:

- ``generator:``: base scenarios (see ``generator.GeneratorConfig``);
- ``runner:``: options for Role B's ``run_scenario`` (see ``ensemble.RunnerOptions``);
- ``analysis:``: ``type`` is one of

  - ``envelope``: scenario envelope, flood frequency and robustness per node;
  - ``morris``: Morris screening (generator ``method: morris``);
  - ``sobol``: Sobol indices (generator ``method: saltelli``);
  - ``sweep``: monotonicity test, one-at-a-time sweep of ``param`` over ``values``;
  - ``factorial``: 2^k interaction analysis of ``factors`` on every base scenario.

Writes everything to ``results/<exp_id>/`` (runs in ``runs/``, tables as CSV, plus
``experiment_manifest.json``). Re-running the same config reuses finished runs.
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import sys
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from floodtwin.uncertainty._role_b import (
    ScenarioSpec,
    get_git_info,
    get_software_versions,
    load_events_config,
    load_parameter_ranges,
    sha256_file,
    sha256_json,
)
from floodtwin.uncertainty.ensemble import (
    RunnerOptions,
    collect_node_summaries,
    failed_fraction,
    run_ensemble,
)
from floodtwin.uncertainty.generate import resolve_network_version
from floodtwin.uncertainty.generator import GeneratorConfig, generate_scenarios, unit_samples
from floodtwin.uncertainty.interactions import (
    Factor,
    factorial_effects,
    make_factorial_specs,
    node_effects,
    summarize_effects,
)
from floodtwin.uncertainty.sensitivity import morris_indices, sobol_indices
from floodtwin.uncertainty.summary import (
    flood_frequency,
    make_sweep_specs,
    monotonicity_from_sweeps,
    scenario_envelope,
    scenario_totals,
)

log = logging.getLogger(__name__)

ANALYSIS_TYPES = ("envelope", "morris", "sobol", "sweep", "factorial")
DEFAULT_OUTPUTS = ("total_flood_volume_m3", "flooded_nodes", "max_node_depth_m")


def load_settings(path: Path = Path("configs/uncertainty.yaml")) -> dict[str, Any]:
    """Role C thresholds and defaults."""
    with Path(path).open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def build_run_specs(
    analysis: dict[str, Any], base: list[ScenarioSpec], ranges: dict, settings: dict
) -> tuple[list[ScenarioSpec], list[Factor]]:
    """Specs to run for this analysis type (base specs, sweeps or factorial combos)."""
    kind = analysis["type"]
    if kind == "sweep":
        return make_sweep_specs(base, analysis["param"], analysis["values"], ranges), []
    if kind == "factorial":
        factors = [Factor.from_dict(f) for f in analysis["factors"]]
        max_k = int(settings["interactions"]["max_full_factorial_k"])
        return make_factorial_specs(base, factors, max_k=max_k), factors
    return base, []


def _complete_factorial(totals: pd.DataFrame, k: int) -> tuple[pd.DataFrame, int]:
    """Keep only base scenarios with all 2^k runs usable; return the table and how many dropped."""
    base = totals["scenario_id"].str.rsplit("_f", n=1).str[0]
    counts = totals.groupby([base, totals["event_id"]])["scenario_id"].transform("size")
    keep = counts == 2**k
    dropped = base[~keep].nunique()
    return totals[keep], int(dropped)


def analyse(
    analysis: dict[str, Any],
    cfg: GeneratorConfig,
    ranges: dict,
    base: list[ScenarioSpec],
    run_specs: list[ScenarioSpec],
    factors: list[Factor],
    nodes: pd.DataFrame,
    out: Path,
    settings: dict,
) -> dict[str, Any]:
    """Compute the analysis tables, write them under ``out`` and return a short summary."""
    env = settings["envelope"]
    thr = float(env["flood_volume_threshold_m3"])
    totals = scenario_totals(nodes, threshold_m3=thr)
    totals.to_csv(out / "scenario_totals.csv", index=False)
    outputs = list(analysis.get("outputs", DEFAULT_OUTPUTS))
    kind = analysis["type"]
    summary: dict[str, Any] = {"analysis": kind, "outputs": outputs}

    if kind == "envelope":
        lo, hi = float(env["lower_quantile"]), float(env["upper_quantile"])
        for metric in ("flood_volume_m3", "max_depth_m"):
            scenario_envelope(nodes, metric, lower=lo, upper=hi).to_csv(
                out / f"envelope_{metric}.csv", index=False
            )
        freq = flood_frequency(
            nodes,
            threshold_m3=thr,
            robust_flooded=float(env["robust_flooded_frequency"]),
            robust_dry=float(env["robust_dry_frequency"]),
        )
        freq.to_csv(out / "flood_frequency.csv", index=False)
        tot_env = scenario_envelope(
            totals.melt(id_vars=["scenario_id", "event_id"]),
            "value",
            lower=lo,
            upper=hi,
            by=("event_id", "variable"),
        )
        tot_env.to_csv(out / "envelope_catchment_totals.csv", index=False)
        summary["robustness_counts"] = (
            freq.groupby(["event_id", "robustness"]).size().unstack(fill_value=0).to_dict("index")
        )
        summary["catchment_totals"] = tot_env.to_dict("records")

    elif kind in ("morris", "sobol"):
        expected = {"morris": "morris", "sobol": "saltelli"}[kind]
        if cfg.method != expected:
            raise ValueError(f"analysis {kind} needs generator method: {expected}")
        names, unit = unit_samples(cfg, ranges)
        results: dict[str, Any] = {}
        for ev in cfg.event_ids:
            ids = [s.scenario_id for s in base if s.event_id == ev]
            for output in outputs:
                if kind == "morris":
                    df = morris_indices(names, unit, totals, ids, output, seed=cfg.seed)
                    df.to_csv(out / f"morris_{ev}_{output}.csv", index=False)
                    results[f"{ev}/{output}"] = (
                        df[["parameter", "mu_star", "mu_star_conf", "sigma"]]
                        .round(4)
                        .to_dict("records")
                    )
                else:
                    first, second = sobol_indices(names, totals, ids, output, seed=cfg.seed)
                    first.to_csv(out / f"sobol_{ev}_{output}.csv", index=False)
                    second.to_csv(out / f"sobol_s2_{ev}_{output}.csv", index=False)
                    results[f"{ev}/{output}"] = (
                        first[["parameter", "S1", "ST"]].round(4).to_dict("records")
                    )
        summary["indices"] = results

    elif kind == "sweep":
        tol = settings["monotonicity"]
        shapes = monotonicity_from_sweeps(
            nodes,
            analysis["param"],
            rel_tol=float(tol["relative_tolerance"]),
            abs_tol=float(tol["absolute_tolerance_m3"]),
        )
        shapes.to_csv(out / "monotonicity_nodes.csv", index=False)
        tot_nodes = totals.rename(columns={"total_flood_volume_m3": "flood_volume_m3"}).assign(
            node_id="__catchment_total__"
        )
        tot_shapes = monotonicity_from_sweeps(
            tot_nodes,
            analysis["param"],
            rel_tol=float(tol["relative_tolerance"]),
            abs_tol=float(tol["absolute_tolerance_m3"]),
        )
        tot_shapes.to_csv(out / "monotonicity_catchment_total.csv", index=False)
        summary["node_shape_counts"] = (
            shapes.groupby(["event_id", "shape"]).size().unstack(fill_value=0).to_dict("index")
        )
        summary["catchment_total_shapes"] = tot_shapes[
            ["base_id", "event_id", "shape", "values"]
        ].to_dict("records")

    elif kind == "factorial":
        complete, dropped = _complete_factorial(totals, len(factors))
        summary["members_dropped_incomplete"] = dropped
        all_effects = pd.concat(
            [factorial_effects(complete, factors, o) for o in outputs], ignore_index=True
        )
        all_effects.to_csv(out / "factorial_effects.csv", index=False)
        eff_sum = summarize_effects(
            all_effects, lower=float(env["lower_quantile"]), upper=float(env["upper_quantile"])
        )
        eff_sum.to_csv(out / "factorial_effects_summary.csv", index=False)
        ne = node_effects(nodes, factors)
        ne_sum = (
            ne.groupby(["event_id", "node_id", "effect"])["delta"]
            .agg(
                median_delta="median",
                share_members_worsened=lambda s: float((s < -thr).mean()),
            )
            .reset_index()
        )
        ne_sum.to_csv(out / "factorial_node_effects_summary.csv", index=False)
        summary["effects"] = eff_sum.round(4).to_dict("records")
        summary["nodes_worsened_by_some_factor"] = int(
            (ne_sum["share_members_worsened"] > 0).groupby(ne_sum["node_id"]).any().sum()
        )
    return summary


def run_experiment(
    config_path: Path, results_dir: Path = Path("results"), n_workers: int | None = None
) -> Path:
    """Generate, run and analyse one experiment; return its results folder."""
    start = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    with Path(config_path).open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    analysis = dict(raw.get("analysis") or {"type": "envelope"})
    if analysis.get("type") not in ANALYSIS_TYPES:
        raise ValueError(f"analysis.type must be one of {ANALYSIS_TYPES}")
    settings = load_settings()
    cfg = GeneratorConfig.from_dict(raw["generator"])
    options = RunnerOptions.from_dict(raw.get("runner"))
    workers = n_workers or int(analysis.get("n_workers", settings["ensemble"]["default_workers"]))

    ranges = load_parameter_ranges(cfg.ranges_path)
    events = load_events_config(cfg.events_path)
    base = generate_scenarios(cfg, ranges, events, resolve_network_version(cfg))
    run_specs, factors = build_run_specs(analysis, base, ranges, settings)

    out = Path(results_dir) / cfg.exp_id
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "scenario_id": s.scenario_id,
                "event_id": s.event_id,
                "seed": s.seed,
                **s.params,
                "modifications": json.dumps(s.to_dict()["modifications"]),
            }
            for s in run_specs
        ]
    ).to_csv(out / "run_specs.csv", index=False)

    index = run_ensemble(run_specs, out / "runs", options=options, n_workers=workers)
    fail = failed_fraction(index)
    include_warn = bool(settings["ensemble"]["include_continuity_warnings"])
    status_counts = index["status"].value_counts().to_dict()
    if fail > float(settings["ensemble"]["max_failed_fraction"]):
        raise RuntimeError(f"{fail:.1%} of runs failed; see {out / 'runs' / 'run_index.csv'}")

    nodes = collect_node_summaries(index, run_specs, include_continuity_warnings=include_warn)
    nodes.to_parquet(out / "nodes.parquet", index=False)
    summary = analyse(analysis, cfg, ranges, base, run_specs, factors, nodes, out, settings)

    git_commit, git_dirty = get_git_info()
    manifest = {
        "exp_id": cfg.exp_id,
        "exp_class": cfg.exp_class,
        "exp_class_note": (
            "B_synthetic results test the method only; they are not validation (P11)"
            if cfg.exp_class == "B_synthetic"
            else ""
        ),
        "config_hash": sha256_json(raw),
        "config": raw,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "network_version": base[0].network_version,
        "model_version": cfg.model_version,
        "input_file_hashes": {
            str(cfg.ranges_path): sha256_file(cfg.ranges_path),
            str(cfg.events_path): sha256_file(cfg.events_path),
            "configs/uncertainty.yaml": sha256_file(Path("configs/uncertainty.yaml")),
        },
        "seed": cfg.seed,
        "n_base_scenarios": len(base),
        "n_runs": len(run_specs),
        "run_status_counts": status_counts,
        "failed_fraction": fail,
        "continuity_warnings_included": include_warn,
        "median_run_time_s": float(index["runtime_s"].median()),
        "summary": summary,
        "software_versions": {**get_software_versions(), "SALib": _salib_version()},
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "workers": workers,
        },
        "start_time_utc": start.isoformat(),
        "end_time_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_s": round(time.perf_counter() - t0, 2),
    }
    (out / "experiment_manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str), encoding="utf-8"
    )
    from floodtwin.uncertainty.result_files import write_ensemble_summaries

    write_ensemble_summaries(out, settings)  # §6.7 files for envelope/factorial experiments
    log.info(
        "experiment %s done: %d runs, status %s -> %s",
        cfg.exp_id,
        len(run_specs),
        status_counts,
        out,
    )
    return out


def _salib_version() -> str | None:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("SALib")
    except PackageNotFoundError:
        return None


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Run a Role C experiment from one config.")
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--results-dir", type=Path, default=Path("results"))
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    run_experiment(args.config, args.results_dir, args.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
