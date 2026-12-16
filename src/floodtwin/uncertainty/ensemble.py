"""Parallel ensemble runner: execute many ``ScenarioSpec`` through Role B's ``run_scenario``.

Each scenario runs in its own process and writes to its own folder
(``<out_dir>/<scenario_id>/``), so runs never share files. pyswmm/SWMM is not safe to
run twice inside one process, which is why processes are used rather than threads.

Runs are resumable: a scenario whose folder already holds a ``manifest.json`` for the
same spec (same scenario_id and parameter-set hash) is reused instead of re-run.
Failures are never dropped silently: they are logged and kept in the run index with
``status="failed"`` and the error message.
"""

from __future__ import annotations

import json
import logging
import traceback
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from floodtwin.uncertainty._role_b import ScenarioSpec, sha256_json

log = logging.getLogger(__name__)

INDEX_COLUMNS = [
    "scenario_id",
    "event_id",
    "status",
    "run_id",
    "runtime_s",
    "runoff_continuity_pct",
    "routing_continuity_pct",
    "node_summary_path",
    "error",
    "reused",
]


@dataclass(frozen=True)
class RunnerOptions:
    """Keyword options forwarded to Role B's ``run_scenario`` (see its docstring).

    Attributes:
        network_path: Network GeoPackage; ``None`` lets the runner use its default.
        use_connectors: Toggle Role A's inferred connectors; ``None`` = config default.
        apply_evidence_status: ``True`` for the reconciled model, ``False`` for the
            official-network baseline (P8).
        run_surface_spreading: Write ``inundation.tif`` per run (slower).
    """

    network_path: Path | None = None
    use_connectors: bool | None = None
    apply_evidence_status: bool = True
    run_surface_spreading: bool = False

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> RunnerOptions:
        raw = dict(raw or {})
        unknown = set(raw) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown runner option keys: {sorted(unknown)}")
        if raw.get("network_path") is not None:
            raw["network_path"] = Path(raw["network_path"])
        return cls(**raw)

    def as_kwargs(self) -> dict[str, Any]:
        kw: dict[str, Any] = {
            "use_connectors": self.use_connectors,
            "apply_evidence_status": self.apply_evidence_status,
            "run_surface_spreading": self.run_surface_spreading,
        }
        if self.network_path is not None:
            kw["network_path"] = self.network_path
        return kw


def _row(spec: ScenarioSpec, **values: Any) -> dict[str, Any]:
    row = {c: None for c in INDEX_COLUMNS}
    row.update(scenario_id=spec.scenario_id, event_id=spec.event_id, reused=False)
    row.update(values)
    return row


def _reusable(spec: ScenarioSpec, run_dir: Path) -> dict[str, Any] | None:
    """Return an index row for an existing finished run of exactly this spec, else ``None``."""
    manifest_path = run_dir / "manifest.json"
    summary_path = run_dir / "node_summary.parquet"
    if not (manifest_path.exists() and summary_path.exists()):
        return None
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    same = (
        m.get("scenario_id") == spec.scenario_id
        and m.get("param_set_hash") == sha256_json(spec.params)
        and m.get("modifications") == spec.to_dict()["modifications"]
    )
    if not same:
        raise FileExistsError(
            f"{run_dir} holds a different run of {spec.scenario_id}; use a new exp_id or "
            f"delete the folder so results never mix"
        )
    ce = m.get("continuity_errors") or {}
    return _row(
        spec,
        status=m.get("status", "ok"),
        run_id=m.get("run_id"),
        runtime_s=m.get("runtime_s"),
        runoff_continuity_pct=ce.get("runoff_pct"),
        routing_continuity_pct=ce.get("flow_routing_pct"),
        node_summary_path=str(summary_path),
        reused=True,
    )


def _run_one(spec_dict: dict[str, Any], run_dir: str, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Process-pool worker: run one spec and return its index row (never raises)."""
    from floodtwin.swmm.runner import run_scenario  # imported in the worker process

    spec = ScenarioSpec.from_dict(spec_dict)
    try:
        res = run_scenario(spec, Path(run_dir), **kwargs)
    except Exception as exc:  # noqa: BLE001 -- any run failure is recorded in the index and logged
        return _row(
            spec,
            status="failed",
            error=f"{type(exc).__name__}: {exc}\n" f"{traceback.format_exc(limit=3)}",
        )
    return _row(
        spec,
        status=res.status,
        run_id=res.run_id,
        runtime_s=res.runtime_s,
        runoff_continuity_pct=res.continuity_errors.get("runoff_pct"),
        routing_continuity_pct=res.continuity_errors.get("flow_routing_pct"),
        node_summary_path=str(res.node_summary_path),
    )


def run_ensemble(
    specs: Sequence[ScenarioSpec],
    out_dir: Path,
    *,
    options: RunnerOptions | None = None,
    n_workers: int = 1,
) -> pd.DataFrame:
    """Run every spec (in parallel when ``n_workers > 1``) and return the run index.

    Args:
        specs: Scenarios to run; scenario_ids must be unique.
        out_dir: Parent folder; each run goes to ``out_dir/<scenario_id>/``.
        options: Options forwarded to ``run_scenario``.
        n_workers: Number of worker processes (1 = run in this process, serially).

    Returns:
        DataFrame with ``INDEX_COLUMNS``, one row per spec, in the order of ``specs``.
        Also written to ``out_dir/run_index.csv``.
    """
    ids = [s.scenario_id for s in specs]
    if len(set(ids)) != len(ids):
        raise ValueError("scenario_ids must be unique within an ensemble")
    options = options or RunnerOptions()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    kwargs = options.as_kwargs()

    rows: dict[str, dict[str, Any]] = {}
    todo: list[ScenarioSpec] = []
    for spec in specs:
        reused = _reusable(spec, out_dir / spec.scenario_id)
        if reused is not None:
            rows[spec.scenario_id] = reused
        else:
            todo.append(spec)
    log.info("ensemble: %d to run, %d reused, %d workers", len(todo), len(rows), n_workers)

    if n_workers <= 1:
        for spec in todo:
            rows[spec.scenario_id] = _run_one(
                spec.to_dict(), str(out_dir / spec.scenario_id), kwargs
            )
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            futures = {
                pool.submit(
                    _run_one, s.to_dict(), str(out_dir / s.scenario_id), kwargs
                ): s.scenario_id
                for s in todo
            }
            for done, fut in enumerate(as_completed(futures), start=1):
                rows[futures[fut]] = fut.result()
                if done % 25 == 0 or done == len(futures):
                    log.info("ensemble: %d/%d runs finished", done, len(futures))

    index = pd.DataFrame([rows[i] for i in ids], columns=INDEX_COLUMNS)
    for r in index[index["status"] == "failed"].itertuples():
        log.warning("run failed: %s: %s", r.scenario_id, str(r.error).splitlines()[0])
    index.to_csv(out_dir / "run_index.csv", index=False)
    return index


def usable_runs(index: pd.DataFrame, *, include_continuity_warnings: bool = False) -> pd.DataFrame:
    """Rows of ``index`` that may enter summaries (``ok``, plus warnings if asked)."""
    ok = {"ok", "continuity_warning"} if include_continuity_warnings else {"ok"}
    return index[index["status"].isin(ok)]


def collect_node_summaries(
    index: pd.DataFrame, specs: Sequence[ScenarioSpec], *, include_continuity_warnings: bool = False
) -> pd.DataFrame:
    """Stack every usable run's ``node_summary.parquet`` into one long table.

    Returns:
        Columns ``scenario_id, event_id, node_id, max_depth_m, flood_volume_m3,
        flood_duration_min, surcharged`` plus one column per parameter (prefixed ``p_``).
        Virtual outfall nodes are already excluded by Role B's runner.
    """
    by_id = {s.scenario_id: s for s in specs}
    frames = []
    for r in usable_runs(
        index, include_continuity_warnings=include_continuity_warnings
    ).itertuples():
        df = pd.read_parquet(r.node_summary_path)
        df.insert(0, "scenario_id", r.scenario_id)
        df.insert(1, "event_id", r.event_id)
        for name, val in by_id[r.scenario_id].params.items():
            df[f"p_{name}"] = val
        frames.append(df.drop(columns=["run_id"], errors="ignore"))
    if not frames:
        raise ValueError("no usable runs to collect")
    return pd.concat(frames, ignore_index=True)


def failed_fraction(index: pd.DataFrame) -> float:
    """Share of runs with ``status == 'failed'``."""
    return float((index["status"] == "failed").mean()) if len(index) else 0.0
