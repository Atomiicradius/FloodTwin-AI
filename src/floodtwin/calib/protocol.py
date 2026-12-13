"""Fixed calibration, freeze, held-out evaluation, and fair-comparison protocol.

Enforces:
- **P6 (separation):** Held-out events (``role == "heldout"``) are strictly rejected
  by ``calibrate_ensemble``.
- **P7 (identifiability):** Calibration returns an *ensemble of acceptable parameter
  sets* (not a single "best" set) plus an identifiability table.
- **P8 (fair comparison):** ``run_fair_comparison`` runs official-network vs.
  reconciled/uncertainty-aware models with identical rainfall, objective, search
  budget, events, and seeds.
- **P11 (synthetic != historical):** ``exp_class`` is propagated into every artifact.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from floodtwin.calib.identifiability import IdentifiabilityRow, analyze_identifiability
from floodtwin.calib.metrics import (
    classification_metrics,
    composite_objective,
    depth_metrics,
    summarize_metric_dicts,
)
from floodtwin.swmm.builder import LoadedNetwork
from floodtwin.swmm.contracts import (
    EXP_CLASS_VALUES,
    ScenarioSpec,
    get_git_info,
    load_swmm_config,
    sha256_json,
)
from floodtwin.swmm.params import ParameterRange, sample_lhs
from floodtwin.swmm.rainfall import EventMeta
from floodtwin.swmm.runner import run_scenario

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FrozenEnsemble:
    """Frozen acceptable parameter ensemble (written to JSON before held-out evaluation)."""

    model_label: str
    exp_class: str
    catchment_id: str
    network_version: str
    model_version: str
    apply_evidence_status: bool
    use_connectors: bool
    calibration_event_ids: tuple[str, ...]
    budget_n: int
    seed: int
    acceptance_threshold: float
    accepted_params: tuple[dict[str, float], ...]
    accepted_objectives: tuple[float, ...]
    git_commit: str | None
    config_hash: str
    frozen_utc: str

    def save(self, path: Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        p.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: Path) -> FrozenEnsemble:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            model_label=str(raw["model_label"]),
            exp_class=str(raw["exp_class"]),
            catchment_id=str(raw["catchment_id"]),
            network_version=str(raw["network_version"]),
            model_version=str(raw["model_version"]),
            apply_evidence_status=bool(raw["apply_evidence_status"]),
            use_connectors=bool(raw["use_connectors"]),
            calibration_event_ids=tuple(raw["calibration_event_ids"]),
            budget_n=int(raw["budget_n"]),
            seed=int(raw["seed"]),
            acceptance_threshold=float(raw["acceptance_threshold"]),
            accepted_params=tuple(raw["accepted_params"]),
            accepted_objectives=tuple(float(x) for x in raw["accepted_objectives"]),
            git_commit=raw.get("git_commit"),
            config_hash=str(raw["config_hash"]),
            frozen_utc=str(raw["frozen_utc"]),
        )


@dataclass(frozen=True)
class CalibrationResult:
    """Full output of a calibration run including all evaluated samples and identifiability."""

    frozen_ensemble: FrozenEnsemble
    all_runs_table: pd.DataFrame
    identifiability: list[IdentifiabilityRow]


@dataclass(frozen=True)
class FairComparisonResult:
    """Side-by-side P8 fair comparison between official-network and reconciled models."""

    official_calibration: CalibrationResult
    reconciled_calibration: CalibrationResult
    official_heldout: dict[str, Any]
    reconciled_heldout: dict[str, Any]


def evaluate_node_summary_against_target(
    node_summary: pd.DataFrame,
    target_node_summary: pd.DataFrame,
    *,
    flood_vol_threshold_m3: float = 1.0,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compare simulated ``node_summary`` against observed/reference node targets.

    Computes flooded-node classification (precision, recall, F1, CSI), depth MAE/RMSE,
    total flood volume relative error, and composite objective.
    """
    merged = target_node_summary[["node_id", "max_depth_m", "flood_volume_m3"]].merge(
        node_summary[["node_id", "max_depth_m", "flood_volume_m3"]],
        on="node_id",
        suffixes=("_obs", "_sim"),
        how="inner",
    )
    if merged.empty:
        raise ValueError("No overlapping node_ids between simulated and target summaries")

    obs_flood = merged["flood_volume_m3_obs"].to_numpy() > flood_vol_threshold_m3
    sim_flood = merged["flood_volume_m3_sim"].to_numpy() > flood_vol_threshold_m3
    cls_m = classification_metrics(obs_flood, sim_flood)
    dep_m = depth_metrics(
        merged["max_depth_m_obs"].to_numpy(),
        merged["max_depth_m_sim"].to_numpy(),
    )
    obs_tot = float(merged["flood_volume_m3_obs"].sum())
    sim_tot = float(merged["flood_volume_m3_sim"].sum())
    vol_rel = abs(sim_tot - obs_tot) / obs_tot if obs_tot > 0.0 else (0.0 if sim_tot == 0.0 else 1.0)

    obj = composite_objective(
        csi=float(cls_m["csi"]),
        depth_mae_m=float(dep_m["mae_m"]) if dep_m["n"] > 0 else None,
        volume_rel_error=vol_rel,
        weights=weights or {"csi_weight": 0.6, "depth_mae_weight": 0.3, "volume_rel_weight": 0.1},
    )
    return {
        **cls_m,
        "depth_mae_m": dep_m["mae_m"],
        "depth_rmse_m": dep_m["rmse_m"],
        "depth_n": dep_m["n"],
        "obs_total_flood_m3": round(obs_tot, 4),
        "sim_total_flood_m3": round(sim_tot, 4),
        "volume_rel_error": round(float(vol_rel), 4),
        "objective": obj,
    }


def calibrate_ensemble(
    *,
    model_label: str,
    exp_class: str,
    network: LoadedNetwork,
    network_version: str,
    model_version: str,
    ranges: dict[str, ParameterRange],
    calibration_events: list[tuple[EventMeta, pd.DataFrame, pd.DataFrame]],
    out_dir: Path,
    budget_n: int,
    seed: int,
    param_names: list[str] | None = None,
    apply_evidence_status: bool = True,
    use_connectors: bool = False,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    config_path: Path | None = None,
    acceptance_quantile: float | None = None,
    evaluator: Callable[[pd.DataFrame, pd.DataFrame], dict[str, Any]] | None = None,
) -> CalibrationResult:
    """Run seeded LHS calibration and return a frozen acceptable parameter ensemble.

    Strictly enforces **P6**: raises ``ValueError`` if any event has ``role == "heldout"``.

    Args:
        model_label: Label such as ``"official_network"`` or ``"reconciled_network"``.
        exp_class: ``"A_unit"`` | ``"B_synthetic"`` | ``"C_historical"``.
        network: Pre-loaded ``LoadedNetwork``.
        network_version: Hash of the network GeoPackage.
        model_version: Builder version/tag string.
        ranges: Parameter ranges from ``configs/params/ranges.yaml``.
        calibration_events: List of ``(EventMeta, rainfall_df, target_node_summary_df)``.
        out_dir: Directory for calibration run outputs and ``frozen_ensemble.json``.
        budget_n: Fixed search budget ``N_cal`` (number of LHS parameter sets).
        seed: Explicit RNG seed.
        param_names: Optional subset of parameter names to vary in LHS.
        apply_evidence_status: Whether to apply ``status_capacity_factor`` to DISPUTED/UNVERIFIED links.
        use_connectors: Whether to include Role A's ``inferred_connections``.
        dem_path: Optional conditioned DEM path.
        mask_path: Optional catchment mask path.
        config_path: Optional ``configs/swmm.yaml`` path.
        acceptance_quantile: Fraction of lowest-objective sets accepted (defaults to config).
        evaluator: Optional custom evaluator ``(sim_node_summary, target_df) -> metrics_dict``.

    Returns:
        ``CalibrationResult`` containing the ``FrozenEnsemble``, run table, and identifiability.
    """
    if exp_class not in EXP_CLASS_VALUES:
        raise ValueError(f"Invalid exp_class {exp_class!r}")
    if not calibration_events:
        raise ValueError("calibration_events must contain at least one event")

    # P6 guardrail: NEVER allow held-out events into calibration
    for ev, _, _ in calibration_events:
        if ev.role == "heldout":
            raise ValueError(
                f"Principle P6 violation: held-out event {ev.event_id!r} cannot be used for calibration!"
            )
        if exp_class == "C_historical" and ev.role == "synthetic":
            raise ValueError(
                f"Principle P11 violation: synthetic event {ev.event_id!r} cannot be tagged C_historical!"
            )

    cfg = load_swmm_config(config_path)
    cal_cfg = cfg["calibration"]
    q_acc = float(acceptance_quantile if acceptance_quantile is not None else cal_cfg["acceptance_quantile"])
    weights = cal_cfg["objective_weights"]
    eval_fn = evaluator or (
        lambda sim_df, tgt_df: evaluate_node_summary_against_target(sim_df, tgt_df, weights=weights)
    )

    samples = sample_lhs(ranges, n_samples=budget_n, seed=seed, param_names=param_names)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    run_records: list[dict[str, Any]] = []
    objectives: list[float] = []

    for i, params in enumerate(samples):
        ev_objs: list[float] = []
        ev_csis: list[float] = []
        ev_maes: list[float] = []
        for ev, rain_df, target_df in calibration_events:
            spec = ScenarioSpec(
                scenario_id=f"{model_label}_cal_{i:04d}_{ev.event_id}",
                exp_class=exp_class,
                catchment_id=ev.catchment_id,
                event_id=ev.event_id,
                network_version=network_version,
                model_version=model_version,
                params=params,
                modifications=[],
                seed=seed + i,
            )
            res = run_scenario(
                spec=spec,
                out_dir=out_dir / f"sample_{i:04d}" / ev.event_id,
                network=network,
                dem_path=dem_path,
                mask_path=mask_path,
                rainfall_df=rain_df,
                config_path=config_path,
                use_connectors=use_connectors,
                apply_evidence_status=apply_evidence_status,
                run_surface_spreading=False,
            )
            sim_df = pd.read_parquet(res.node_summary_path)
            metrics = eval_fn(sim_df, target_df)
            ev_objs.append(float(metrics["objective"]))
            ev_csis.append(float(metrics.get("csi", 0.0)))
            ev_maes.append(float(metrics.get("depth_mae_m", float("nan"))))

        mean_obj = float(np.mean(ev_objs))
        objectives.append(mean_obj)
        rec = dict(params)
        rec["sample_idx"] = i
        rec["objective"] = round(mean_obj, 6)
        rec["mean_csi"] = round(float(np.mean(ev_csis)), 4)
        rec["mean_depth_mae_m"] = round(float(np.nanmean(ev_maes)), 4)
        run_records.append(rec)

    all_df = pd.DataFrame(run_records)
    threshold = float(np.quantile(objectives, q_acc))
    accepted_mask = all_df["objective"].to_numpy() <= threshold + 1e-12
    # Guarantee at least 2 accepted sets when budget_n >= 2 so ensemble spread is defined
    if int(np.sum(accepted_mask)) < min(2, budget_n):
        order = np.argsort(objectives)[: min(2, budget_n)]
        accepted_mask = np.zeros(budget_n, dtype=bool)
        accepted_mask[order] = True
        threshold = float(np.max(np.asarray(objectives)[accepted_mask]))

    all_df["accepted"] = accepted_mask
    accepted_df = all_df[accepted_mask].reset_index(drop=True)

    ident_rows = analyze_identifiability(
        all_samples=all_df,
        accepted_samples=accepted_df,
        objectives=objectives,
        ranges=ranges,
        ident_cfg=cal_cfg.get("identifiability"),
    )

    git_commit, _ = get_git_info()
    frozen = FrozenEnsemble(
        model_label=model_label,
        exp_class=exp_class,
        catchment_id=calibration_events[0][0].catchment_id,
        network_version=network_version,
        model_version=model_version,
        apply_evidence_status=apply_evidence_status,
        use_connectors=use_connectors,
        calibration_event_ids=tuple(ev.event_id for ev, _, _ in calibration_events),
        budget_n=int(budget_n),
        seed=int(seed),
        acceptance_threshold=round(threshold, 6),
        accepted_params=tuple(samples[idx] for idx in np.nonzero(accepted_mask)[0]),
        accepted_objectives=tuple(round(float(objectives[idx]), 6) for idx in np.nonzero(accepted_mask)[0]),
        git_commit=git_commit,
        config_hash=sha256_json(cfg),
        frozen_utc=datetime.now(timezone.utc).isoformat(),
    )
    frozen.save(out_dir / "frozen_ensemble.json")
    all_df.to_parquet(out_dir / "calibration_runs.parquet", index=False)

    return CalibrationResult(
        frozen_ensemble=frozen,
        all_runs_table=all_df,
        identifiability=ident_rows,
    )


def evaluate_heldout(
    *,
    frozen: FrozenEnsemble,
    network: LoadedNetwork,
    heldout_events: list[tuple[EventMeta, pd.DataFrame, pd.DataFrame]],
    out_dir: Path,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    config_path: Path | None = None,
    evaluator: Callable[[pd.DataFrame, pd.DataFrame], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate a frozen parameter ensemble **once** on held-out events (P6).

    Rejects any event that appeared in ``frozen.calibration_event_ids``.
    """
    cfg = load_swmm_config(config_path)
    weights = cfg["calibration"]["objective_weights"]
    eval_fn = evaluator or (
        lambda sim_df, tgt_df: evaluate_node_summary_against_target(sim_df, tgt_df, weights=weights)
    )
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    per_event: dict[str, Any] = {}
    for ev, rain_df, target_df in heldout_events:
        if ev.event_id in frozen.calibration_event_ids:
            raise ValueError(
                f"Principle P6 violation: event {ev.event_id!r} was used in calibration "
                "and cannot be evaluated as held-out!"
            )
        member_metrics: list[dict[str, Any]] = []
        for idx, params in enumerate(frozen.accepted_params):
            spec = ScenarioSpec(
                scenario_id=f"{frozen.model_label}_heldout_{ev.event_id}_{idx:03d}",
                exp_class=frozen.exp_class,
                catchment_id=ev.catchment_id,
                event_id=ev.event_id,
                network_version=frozen.network_version,
                model_version=frozen.model_version,
                params=params,
                modifications=[],
                seed=frozen.seed + 10_000 + idx,
            )
            res = run_scenario(
                spec=spec,
                out_dir=out_dir / ev.event_id / f"member_{idx:03d}",
                network=network,
                dem_path=dem_path,
                mask_path=mask_path,
                rainfall_df=rain_df,
                config_path=config_path,
                use_connectors=frozen.use_connectors,
                apply_evidence_status=frozen.apply_evidence_status,
                run_surface_spreading=False,
            )
            sim_df = pd.read_parquet(res.node_summary_path)
            member_metrics.append(eval_fn(sim_df, target_df))

        per_event[ev.event_id] = {
            "event_role": ev.role,
            "exp_class": frozen.exp_class,
            "n_ensemble": len(member_metrics),
            "summary": summarize_metric_dicts(
                member_metrics,
                ["precision", "recall", "f1", "csi", "depth_mae_m", "depth_rmse_m", "volume_rel_error", "objective"],
            ),
            "members": member_metrics,
        }

    report = {
        "model_label": frozen.model_label,
        "exp_class": frozen.exp_class,
        "network_version": frozen.network_version,
        "model_version": frozen.model_version,
        "frozen_utc": frozen.frozen_utc,
        "events": per_event,
    }
    (out_dir / "heldout_evaluation.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    return report


def run_fair_comparison(
    *,
    exp_class: str,
    network: LoadedNetwork,
    network_version: str,
    model_version: str,
    ranges: dict[str, ParameterRange],
    calibration_events: list[tuple[EventMeta, pd.DataFrame, pd.DataFrame]],
    heldout_events: list[tuple[EventMeta, pd.DataFrame, pd.DataFrame]],
    out_dir: Path,
    budget_n: int,
    seed: int,
    param_names: list[str] | None = None,
    reconciled_use_connectors: bool = True,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    config_path: Path | None = None,
) -> FairComparisonResult:
    """Run P8 fair comparison: official-network vs. reconciled/uncertainty-aware model.

    Both models receive identical rainfall, objective, search budget ``budget_n``,
    calibration/held-out events, and RNG ``seed``. Only the drainage representation
    differs (``apply_evidence_status`` and ``use_connectors``).
    """
    out_dir = Path(out_dir)
    official_cal = calibrate_ensemble(
        model_label="official_network",
        exp_class=exp_class,
        network=network,
        network_version=network_version,
        model_version=model_version,
        ranges=ranges,
        calibration_events=calibration_events,
        out_dir=out_dir / "official" / "calibration",
        budget_n=budget_n,
        seed=seed,
        param_names=param_names,
        apply_evidence_status=False,
        use_connectors=False,
        dem_path=dem_path,
        mask_path=mask_path,
        config_path=config_path,
    )
    reconciled_cal = calibrate_ensemble(
        model_label="reconciled_network",
        exp_class=exp_class,
        network=network,
        network_version=network_version,
        model_version=model_version,
        ranges=ranges,
        calibration_events=calibration_events,
        out_dir=out_dir / "reconciled" / "calibration",
        budget_n=budget_n,
        seed=seed,
        param_names=param_names,
        apply_evidence_status=True,
        use_connectors=reconciled_use_connectors,
        dem_path=dem_path,
        mask_path=mask_path,
        config_path=config_path,
    )
    official_ho = evaluate_heldout(
        frozen=official_cal.frozen_ensemble,
        network=network,
        heldout_events=heldout_events,
        out_dir=out_dir / "official" / "heldout",
        dem_path=dem_path,
        mask_path=mask_path,
        config_path=config_path,
    )
    reconciled_ho = evaluate_heldout(
        frozen=reconciled_cal.frozen_ensemble,
        network=network,
        heldout_events=heldout_events,
        out_dir=out_dir / "reconciled" / "heldout",
        dem_path=dem_path,
        mask_path=mask_path,
        config_path=config_path,
    )
    return FairComparisonResult(
        official_calibration=official_cal,
        reconciled_calibration=reconciled_cal,
        official_heldout=official_ho,
        reconciled_heldout=reconciled_ho,
    )
