"""SWMM scenario runner (`run_scenario`), `.rpt` continuity parser, and output writers.

Implements the Role B -> Role C/D runner contract (``context/data-and-contracts.md`` §6.2–6.3):
- ``run_scenario(spec: ScenarioSpec, out_dir: Path, ...) -> RunResult``
- Writes ``node_summary.parquet``, optional ``node_timeseries.parquet``,
  optional ``inundation.tif`` (via ``floodtwin.surface``), and ``manifest.json``.
- Parses continuity errors directly from the SWMM ``.rpt`` file (working around the
  pyswmm 2.2.0 ``Simulation.runoff_error == 0.0`` quirk documented in Phase 1).
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from pyswmm import Nodes, Simulation

from floodtwin.swmm.builder import LoadedNetwork, build_swmm_inp, load_network_gpkg
from floodtwin.swmm.contracts import (
    RunResult,
    ScenarioSpec,
    load_swmm_config,
    make_run_id,
    sha256_file,
    sha256_json,
    write_manifest,
)
from floodtwin.swmm.rainfall import (
    load_events_config,
    load_rainfall_file,
    make_synthetic_hyetograph,
)

log = logging.getLogger(__name__)

_RUNOFF_CONT_RE = re.compile(r"Runoff Quantity Continuity.*?Continuity Error \(%\)\s*\.*\s*([-+]?\d+\.\d+)", re.S)
_ROUTING_CONT_RE = re.compile(r"Flow Routing Continuity.*?Continuity Error \(%\)\s*\.*\s*([-+]?\d+\.\d+)", re.S)


def parse_rpt_continuity_errors(rpt_path: Path) -> dict[str, float | None]:
    """Extract runoff and flow-routing continuity errors (%) from a SWMM ``.rpt`` file."""
    text = Path(rpt_path).read_text(encoding="utf-8", errors="replace")
    m_runoff = _RUNOFF_CONT_RE.search(text)
    m_routing = _ROUTING_CONT_RE.search(text)
    return {
        "runoff_pct": float(m_runoff.group(1)) if m_runoff else None,
        "flow_routing_pct": float(m_routing.group(1)) if m_routing else None,
    }


def _resolve_event_rainfall(
    spec: ScenarioSpec,
    cfg: dict[str, Any],
    rainfall_df: pd.DataFrame | None,
    rainfall_path: Path | None,
    events_path: Path | None,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Resolve rainfall DataFrame for ``spec`` and return ``(df, input_hashes)``."""
    hashes: dict[str, str] = {}
    if rainfall_df is not None:
        return rainfall_df, hashes
    if rainfall_path is not None:
        p = Path(rainfall_path)
        hashes["rainfall"] = sha256_file(p)
        return load_rainfall_file(p, event_id=spec.event_id), hashes

    events_cfg_path = events_path or Path(cfg["project"]["events_config"])
    events = load_events_config(events_cfg_path)
    if spec.event_id not in events:
        raise ValueError(
            f"event_id={spec.event_id!r} not found in {events_cfg_path} and no rainfall_df provided"
        )
    ev = events[spec.event_id]
    if ev.role == "synthetic":
        if spec.exp_class == "C_historical":
            raise ValueError(
                f"Cannot run synthetic event {ev.event_id!r} with exp_class='C_historical' (P11)"
            )
        total_mm = ev.total_rain_mm if ev.total_rain_mm is not None else 80.0
        return (
            make_synthetic_hyetograph(
                event_id=ev.event_id,
                start_utc=ev.start_utc,
                end_utc=ev.end_utc,
                total_rain_mm=total_mm,
                interval_min=ev.interval_min,
            ),
            hashes,
        )
    raise FileNotFoundError(
        f"Historical event {ev.event_id!r} requires a real 15-min rainfall file (rainfall_path); "
        "KSNDMC series are not yet available in the repository."
    )


def run_scenario(
    spec: ScenarioSpec,
    out_dir: Path,
    *,
    network: LoadedNetwork | None = None,
    network_path: Path | None = None,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    rainfall_df: pd.DataFrame | None = None,
    rainfall_path: Path | None = None,
    config_path: Path | None = None,
    events_path: Path | None = None,
    use_connectors: bool | None = None,
    apply_evidence_status: bool = True,
    record_timeseries: bool = False,
    run_surface_spreading: bool = False,
    run_id: str | None = None,
) -> RunResult:
    """Execute one deterministic SWMM scenario and write all contract outputs.

    Args:
        spec: ``ScenarioSpec`` matching ``context/data-and-contracts.md`` §6.2.
        out_dir: Directory where ``.inp``, ``.rpt``, ``node_summary.parquet``,
            optional ``node_timeseries.parquet``, optional ``inundation.tif``,
            and ``manifest.json`` are written.
        network: Pre-loaded ``LoadedNetwork`` (skips re-reading GeoPackage in ensembles).
        network_path: Path to ``network_v2.gpkg`` (used if ``network`` is None).
        dem_path: Path to conditioned DEM GeoTIFF (EPSG:32643). Defaults to
            ``data/processed/<catchment_id>/terrain/dem_conditioned.tif`` if present.
        mask_path: Path to ``catchment_mask.tif`` (EPSG:32643).
        rainfall_df: Optional pre-loaded validated §6.5 rainfall DataFrame.
        rainfall_path: Optional path to rainfall Parquet/CSV file.
        config_path: Optional path to ``configs/swmm.yaml``.
        events_path: Optional path to ``configs/events.yaml``.
        use_connectors: Toggle Role A's 5 ``inferred_connections`` (default from config).
        apply_evidence_status: Apply ``status_capacity_factor`` to DISPUTED/UNVERIFIED
            links (``True`` for reconciled model, ``False`` for official baseline, P8).
        record_timeseries: If ``True``, write ``node_timeseries.parquet``.
        run_surface_spreading: If ``True`` and ``dem_path`` exists, run volume-fill
            surface spreading and write ``inundation.tif``.
        run_id: Optional deterministic run_id override.

    Returns:
        ``RunResult`` with paths, continuity errors, runtime, and model hash.
    """
    t0 = time.perf_counter()
    start_utc = datetime.now(timezone.utc)
    cfg = load_swmm_config(config_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = run_id or make_run_id(spec, start_utc)

    expected_crs = str(cfg["project"]["crs_metric"])
    catchment_dir = Path(cfg["project"]["data_processed_dir"]) / spec.catchment_id

    if network is None:
        net_p = Path(network_path) if network_path is not None else catchment_dir / "network_v2.gpkg"
        network = load_network_gpkg(net_p, expected_crs=expected_crs)

    if dem_path is None:
        candidate_dem = catchment_dir / "terrain" / "dem_conditioned.tif"
        dem_path = candidate_dem if candidate_dem.exists() else None
    if mask_path is None:
        candidate_mask = catchment_dir / "terrain" / "catchment_mask.tif"
        mask_path = candidate_mask if candidate_mask.exists() else None

    rain_df, input_hashes = _resolve_event_rainfall(spec, cfg, rainfall_df, rainfall_path, events_path)
    input_hashes["network_gpkg"] = sha256_file(network.source_path)
    if dem_path is not None and Path(dem_path).exists():
        input_hashes["dem_conditioned"] = sha256_file(Path(dem_path))
    if mask_path is not None and Path(mask_path).exists():
        input_hashes["catchment_mask"] = sha256_file(Path(mask_path))

    built = build_swmm_inp(
        network=network,
        rainfall_df=rain_df,
        spec=spec,
        cfg=cfg,
        dem_path=dem_path,
        mask_path=mask_path,
        use_connectors=use_connectors,
        apply_evidence_status=apply_evidence_status,
    )

    inp_path = out_dir / "model.inp"
    rpt_path = out_dir / "model.rpt"
    out_bin_path = out_dir / "model.out"
    inp_path.write_text(built.inp_text, encoding="utf-8")

    # Execute SWMM via pyswmm
    max_depth: dict[str, float] = {nid: 0.0 for nid in built.node_ids}
    flood_vol_m3: dict[str, float] = {nid: 0.0 for nid in built.node_ids}
    flood_dur_s: dict[str, float] = {nid: 0.0 for nid in built.node_ids}
    surcharged: dict[str, bool] = {nid: False for nid in built.node_ids}
    ts_rows: list[dict[str, Any]] = []

    with Simulation(str(inp_path), reportfile=str(rpt_path), outputfile=str(out_bin_path)) as sim:
        node_objs = {nid: Nodes(sim)[nid] for nid in built.node_ids}
        prev_time: datetime | None = None
        for _ in sim:
            curr_time = sim.current_time
            dt_s = (curr_time - prev_time).total_seconds() if prev_time is not None else 0.0
            prev_time = curr_time
            curr_utc = curr_time.replace(tzinfo=timezone.utc) if curr_time.tzinfo is None else curr_time.astimezone(timezone.utc)

            for nid, nobj in node_objs.items():
                d = float(nobj.depth)
                if d > max_depth[nid]:
                    max_depth[nid] = d
                q_flood = float(nobj.flooding)  # m3/s in CMS mode
                step_vol = q_flood * dt_s if (q_flood > 0.0 and dt_s > 0.0) else 0.0
                if q_flood > 0.0:
                    flood_vol_m3[nid] += step_vol
                    flood_dur_s[nid] += dt_s
                    surcharged[nid] = True
                elif float(nobj.full_depth) > 0.0 and d >= float(nobj.full_depth):
                    surcharged[nid] = True

                if record_timeseries:
                    ts_rows.append(
                        {
                            "run_id": rid,
                            "node_id": nid,
                            "timestamp_utc": curr_utc,
                            "depth_m": d,
                            "flooding_cms": q_flood,
                            "flood_volume_m3": step_vol,
                        }
                    )

        # Cross-check cumulative flood volume from pyswmm statistics where available
        for nid, nobj in node_objs.items():
            stats = getattr(nobj, "statistics", None)
            if isinstance(stats, dict):
                stat_vol = stats.get("flooding_volume")
                if stat_vol is not None and float(stat_vol) > flood_vol_m3[nid]:
                    flood_vol_m3[nid] = float(stat_vol)
                stat_dur = stats.get("flooding_duration")
                if stat_dur is not None and float(stat_dur) > 0:
                    flood_dur_s[nid] = float(stat_dur) * 60.0  # pyswmm stats duration is minutes
                if stats.get("surcharge_duration", 0.0) > 0.0:
                    surcharged[nid] = True

    continuity = parse_rpt_continuity_errors(rpt_path)
    max_err = float(cfg["swmm"]["max_continuity_error_pct"])
    status = "ok"
    for key in ("runoff_pct", "flow_routing_pct"):
        val = continuity.get(key)
        if val is None or abs(val) >= max_err:
            status = "continuity_warning"
            log.warning(
                "SWMM continuity check flagged for run %s: %s=%s (threshold ±%.1f%%)",
                rid,
                key,
                val,
                max_err,
            )

    summary_df = pd.DataFrame(
        [
            {
                "run_id": rid,
                "node_id": nid,
                "max_depth_m": round(max_depth[nid], 5),
                "flood_volume_m3": round(flood_vol_m3[nid], 4),
                "flood_duration_min": round(flood_dur_s[nid] / 60.0, 3),
                "surcharged": bool(surcharged[nid]),
            }
            for nid in built.node_ids
        ]
    )
    node_summary_path = out_dir / "node_summary.parquet"
    summary_df.to_parquet(node_summary_path, index=False)

    node_ts_path: Path | None = None
    if record_timeseries:
        node_ts_path = out_dir / "node_timeseries.parquet"
        pd.DataFrame(ts_rows).to_parquet(node_ts_path, index=False)

    inundation_path: Path | None = None
    surface_meta: dict[str, Any] | None = None
    if run_surface_spreading and dem_path is not None and Path(dem_path).exists():
        from floodtwin.surface.spread import spread_node_flooding

        inundation_path = out_dir / "inundation.tif"
        extent_path = out_dir / "extent_mask.tif"
        spread_res = spread_node_flooding(
            node_summary=summary_df,
            nodes=network.nodes,
            dem_path=Path(dem_path),
            mask_path=Path(mask_path) if mask_path is not None else None,
            out_depth_path=inundation_path,
            out_extent_path=extent_path,
            cfg=cfg["surface"],
            expected_crs=expected_crs,
        )
        per_node_spread_path = out_dir / "per_node_spread_summary.parquet"
        spread_res.per_node_summary.to_parquet(per_node_spread_path, index=False)
        surface_meta = spread_res.to_manifest_dict()
        surface_meta["out_extent_path"] = str(extent_path)
        surface_meta["per_node_spread_summary_path"] = str(per_node_spread_path)

    runtime_s = time.perf_counter() - t0
    end_utc = datetime.now(timezone.utc)
    manifest_path = write_manifest(
        out_dir / "manifest.json",
        run_id=rid,
        spec=spec,
        config_hash=sha256_json(cfg),
        model_inp_hash=built.inp_hash,
        input_file_hashes=input_hashes,
        continuity_errors=continuity,
        start_utc=start_utc,
        end_utc=end_utc,
        runtime_s=runtime_s,
        extra={
            "status": status,
            "connector_mode": built.connector_mode,
            "active_connector_ids": list(built.active_connector_ids),
            "virtual_outfall_nodes": list(built.virtual_outfall_nodes),
            "apply_evidence_status": bool(apply_evidence_status),
            "subcatchment_count": built.subcatchment_count,
            "total_catchment_area_ha": built.total_catchment_area_ha,
            "total_flood_volume_m3": round(float(summary_df["flood_volume_m3"].sum()), 4),
            "flooded_node_count": int((summary_df["flood_volume_m3"] > 0.0).sum()),
            "surface_spreading": surface_meta,
        },
    )

    return RunResult(
        run_id=rid,
        status=status,
        runtime_s=runtime_s,
        continuity_errors=continuity,
        node_summary_path=node_summary_path,
        node_timeseries_path=node_ts_path,
        inundation_path=inundation_path,
        manifest_path=manifest_path,
        inp_path=inp_path,
        rpt_path=rpt_path,
        model_hash=built.inp_hash,
    )
