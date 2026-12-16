"""Programmatic network_v2.gpkg -> SWMM 5 .inp builder.

Never hand-edit generated ``.inp`` files (AGENTS.md hard rule 11).
Every generated ``.inp`` is deterministic and versioned by its SHA-256 content hash.

Input contract: ``context/data-and-contracts.md`` §6.1 & Role A D-004 (``network_v2.gpkg``).
CRS: strictly ``EPSG:32643`` (metres). Units: SI (m, m3, s, m3/s, mm). Time: UTC.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio

from floodtwin.swmm.contracts import (
    EVIDENCE_STATUS_VALUES,
    Modification,
    ScenarioSpec,
    make_rng,
    sha256_bytes,
)
from floodtwin.swmm.rainfall import format_swmm_timeseries
from floodtwin.swmm.subcatchments import (
    SubcatchmentSpec,
    build_subcatchments_from_terrain,
    build_subcatchments_uniform_fallback,
)

log = logging.getLogger(__name__)

REQUIRED_NODE_COLS = {"node_id", "geometry", "elev_m", "node_type", "provenance_elev"}
REQUIRED_LINK_COLS = {
    "link_id",
    "from_node",
    "to_node",
    "geometry",
    "hierarchy",
    "length_m",
    "evidence_score",
    "evidence_status",
    "direction_provenance",
    "evidence_notes",
}


@dataclass(frozen=True)
class LoadedNetwork:
    """Validated Role A network GeoPackage layers in EPSG:32643."""

    nodes: gpd.GeoDataFrame
    links: gpd.GeoDataFrame
    inferred_connections: gpd.GeoDataFrame
    catchment: gpd.GeoDataFrame
    source_path: Path


@dataclass(frozen=True)
class BuiltModel:
    """Generated SWMM .inp content, content hash, and provenance metadata."""

    inp_text: str
    inp_hash: str
    connector_mode: str
    active_connector_ids: tuple[str, ...]
    node_ids: tuple[str, ...]
    link_ids: tuple[str, ...]
    virtual_outfall_nodes: tuple[str, ...]
    subcatchment_count: int
    total_catchment_area_ha: float


def load_network_gpkg(path: Path, expected_crs: str = "EPSG:32643") -> LoadedNetwork:
    """Load and validate Role A's ``network_v<N>.gpkg`` (strict CRS & contract checks).

    Args:
        path: Path to ``network_v2.gpkg`` (or compatible contract GeoPackage).
        expected_crs: Required metric CRS (default ``EPSG:32643``).

    Returns:
        ``LoadedNetwork`` containing validated GeoDataFrames.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        ValueError: If required layers, columns, CRS, or enums are invalid.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(
            f"Network GeoPackage not found: {p}. Run Role A's pipeline to generate network_v2.gpkg."
        )
    available_layers = {name for name, _ in pyogrio.list_layers(p)}
    for req in ("nodes", "links", "catchment"):
        if req not in available_layers:
            raise ValueError(f"Network GeoPackage {p} missing required layer {req!r}")

    nodes = gpd.read_file(p, layer="nodes")
    links = gpd.read_file(p, layer="links")
    catchment = gpd.read_file(p, layer="catchment")

    for name, gdf in (("nodes", nodes), ("links", links), ("catchment", catchment)):
        if gdf.crs is None or gdf.crs.to_string() != expected_crs:
            raise ValueError(f"Layer {name!r} in {p} must have CRS {expected_crs}, got {gdf.crs}")

    miss_n = REQUIRED_NODE_COLS - set(nodes.columns)
    miss_l = REQUIRED_LINK_COLS - set(links.columns)
    if miss_n:
        raise ValueError(f"nodes layer missing contract columns: {sorted(miss_n)}")
    if miss_l:
        raise ValueError(f"links layer missing contract columns: {sorted(miss_l)}")

    bad_status = set(links["evidence_status"].dropna()) - EVIDENCE_STATUS_VALUES
    if bad_status:
        raise ValueError(f"links layer has invalid evidence_status values: {sorted(bad_status)}")

    if "inferred_connections" in available_layers:
        conns = gpd.read_file(p, layer="inferred_connections")
        if len(conns) and (conns.crs is None or conns.crs.to_string() != expected_crs):
            raise ValueError(
                f"inferred_connections CRS must be {expected_crs}, got {conns.crs}"
            )
    else:
        conns = gpd.GeoDataFrame(
            columns=["conn_id", "from_node", "to_node", "length_m", "geometry"],
            geometry="geometry",
            crs=expected_crs,
        )

    return LoadedNetwork(
        nodes=nodes.sort_values("node_id").reset_index(drop=True),
        links=links.sort_values("link_id").reset_index(drop=True),
        inferred_connections=conns.reset_index(drop=True),
        catchment=catchment.reset_index(drop=True),
        source_path=p,
    )


def _format_interval_hhmm(interval_min: int) -> str:
    hours, mins = divmod(int(interval_min), 60)
    return f"{hours}:{mins:02d}"


def build_swmm_inp(
    network: LoadedNetwork,
    rainfall_df: pd.DataFrame,
    spec: ScenarioSpec,
    cfg: dict[str, Any],
    *,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    use_connectors: bool | None = None,
    apply_evidence_status: bool = True,
) -> BuiltModel:
    """Programmatically build a deterministic SWMM 5 ``.inp`` string from ``network_v2``.

    Args:
        network: Validated ``LoadedNetwork`` in EPSG:32643.
        rainfall_df: Validated §6.5 UTC rainfall DataFrame.
        spec: ``ScenarioSpec`` containing sampled parameters and single-factor modifications.
        cfg: Parsed ``configs/swmm.yaml`` configuration dictionary.
        dem_path: Optional path to conditioned DEM GeoTIFF (EPSG:32643) for subcatchments.
        mask_path: Optional path to ``catchment_mask.tif`` (EPSG:32643).
        use_connectors: Override default connector switch (``False`` = mapped only,
            ``True`` = include all 5 ``inferred_connections``). Per-connector
            ``Modification(kind="connection", ...)`` always takes precedence.
        apply_evidence_status: If ``True`` (reconciled/uncertainty-aware model), apply
            ``params['status_capacity_factor']`` to links whose ``evidence_status`` is in
            ``cfg['swmm']['apply_status_capacity_to']``. Set ``False`` for the
            official-network baseline in fair comparisons (P8).

    Returns:
        ``BuiltModel`` with ``inp_text``, SHA-256 ``inp_hash``, and structural metadata.
    """
    swmm_cfg = cfg["swmm"]
    expected_crs = str(cfg["project"]["crs_metric"])
    params = dict(spec.params)

    # 1. Resolve active connectors
    default_conn = (
        bool(use_connectors)
        if use_connectors is not None
        else bool(swmm_cfg.get("default_use_connectors", False))
    )
    all_conn_ids = (
        list(network.inferred_connections["conn_id"].astype(str))
        if len(network.inferred_connections)
        else []
    )
    active_conns: set[str] = set(all_conn_ids) if default_conn else set()

    # Track global / per-target modifications
    rainfall_scale = float(params.get("rainfall_scale", 1.0))
    imperv_scale = 1.0
    infil_scale = 1.0
    link_cap_mult: dict[str, float] = {}
    link_blockage: dict[str, float] = {}
    link_roughness_override: dict[str, float] = {}
    reversed_links: set[str] = set()
    global_cap_mult = 1.0
    global_roughness_mult = 1.0

    for mod in spec.modifications:
        if mod.kind == "connection":
            if mod.target in ("all", "global"):
                active_conns = set(all_conn_ids) if bool(mod.value) else set()
            elif mod.target in all_conn_ids:
                if bool(mod.value):
                    active_conns.add(mod.target)
                else:
                    active_conns.discard(mod.target)
            else:
                raise ValueError(
                    f"Connection modification target {mod.target!r} not in inferred_connections "
                    f"{all_conn_ids}"
                )
        elif mod.kind == "rainfall_scale":
            rainfall_scale *= float(mod.value)
        elif mod.kind == "imperviousness":
            imperv_scale *= float(mod.value)
        elif mod.kind == "infiltration":
            infil_scale *= float(mod.value)
        elif mod.kind == "capacity_factor":
            val = float(mod.value)
            if val <= 0:
                raise ValueError(f"capacity_factor must be > 0, got {val}")
            if mod.target == "global":
                global_cap_mult *= val
            elif mod.target == "disputed":
                for row in network.links.itertuples():
                    if row.evidence_status == "DISPUTED":
                        lid = str(row.link_id)
                        link_cap_mult[lid] = link_cap_mult.get(lid, 1.0) * val
            else:
                link_cap_mult[mod.target] = link_cap_mult.get(mod.target, 1.0) * val
        elif mod.kind == "blockage":
            val = float(mod.value)
            if not (0.0 <= val < 1.0):
                raise ValueError(f"blockage must be in [0, 1), got {val}")
            if mod.target == "global":
                for row in network.links.itertuples():
                    link_blockage[str(row.link_id)] = val
            elif mod.target == "disputed":
                for row in network.links.itertuples():
                    if row.evidence_status == "DISPUTED":
                        link_blockage[str(row.link_id)] = val
            else:
                link_blockage[mod.target] = val
        elif mod.kind == "roughness":
            val = float(mod.value)
            if val <= 0:
                raise ValueError(f"roughness must be > 0, got {val}")
            if mod.target == "global":
                global_roughness_mult *= val
            else:
                link_roughness_override[mod.target] = val
        elif mod.kind == "invert_slope_direction":
            should_reverse = bool(mod.value) if isinstance(mod.value, bool) else (float(mod.value) < 0)
            if should_reverse:
                reversed_links.add(mod.target)
            else:
                reversed_links.discard(mod.target)
        else:
            raise ValueError(f"Unsupported Modification.kind: {mod.kind!r}")

    # 2. Build active conduits table (mapped links + active inferred connectors)
    base_diam = float(params.get("conduit_diameter_m", 1.0))
    min_diam = float(swmm_cfg["min_conduit_diameter_m"])
    base_n = float(params.get("conduit_manning_n", 0.020)) * global_roughness_mult
    base_blockage = float(np.clip(params.get("blockage_fraction", 0.0), 0.0, 0.95))
    status_cap = float(params.get("status_capacity_factor", 1.0))
    status_targets = set(swmm_cfg.get("apply_status_capacity_to", ["DISPUTED", "UNVERIFIED"]))
    min_len = float(swmm_cfg.get("min_conduit_length_m", 1.0))

    conduit_rows: list[dict[str, Any]] = []
    outgoing_counts: dict[str, int] = {str(nid): 0 for nid in network.nodes["node_id"]}
    incoming_counts: dict[str, int] = {str(nid): 0 for nid in network.nodes["node_id"]}

    for row in network.links.itertuples():
        lid = str(row.link_id)
        u = str(row.from_node)
        v = str(row.to_node)
        if lid in reversed_links:
            u, v = v, u
        outgoing_counts[u] = outgoing_counts.get(u, 0) + 1
        incoming_counts[v] = incoming_counts.get(v, 0) + 1

        # Evidence-status capacity factor (only in reconciled/uncertainty-aware mode)
        ev_mult = status_cap if (apply_evidence_status and row.evidence_status in status_targets) else 1.0
        cap_m = global_cap_mult * ev_mult * link_cap_mult.get(lid, 1.0)
        blk = link_blockage.get(lid, base_blockage if (apply_evidence_status and row.evidence_status == "DISPUTED") else 0.0)
        # Effective circular diameter preserving cross-sectional area scaling: D_eff = D * sqrt(cap_m * (1 - blk))
        eff_diam = max(base_diam * float(np.sqrt(max(cap_m * (1.0 - blk), 1e-4))), min_diam)
        manning_n = link_roughness_override.get(lid, base_n)
        length_m = max(float(row.length_m), min_len)

        conduit_rows.append(
            {
                "link_id": lid,
                "from_node": u,
                "to_node": v,
                "length_m": length_m,
                "roughness": manning_n,
                "diameter_m": eff_diam,
            }
        )

    sorted_active_conns = sorted(active_conns)
    if sorted_active_conns and len(network.inferred_connections):
        conn_df = network.inferred_connections[
            network.inferred_connections["conn_id"].astype(str).isin(sorted_active_conns)
        ].sort_values("conn_id")
        conn_diam = float(swmm_cfg.get("connector_diameter_m", base_diam))
        conn_n = float(swmm_cfg.get("connector_manning_n", 0.030))
        for row in conn_df.itertuples():
            cid = str(row.conn_id)
            u = str(row.from_node)
            v = str(row.to_node)
            outgoing_counts[u] = outgoing_counts.get(u, 0) + 1
            incoming_counts[v] = incoming_counts.get(v, 0) + 1
            conduit_rows.append(
                {
                    "link_id": cid,
                    "from_node": u,
                    "to_node": v,
                    "length_m": max(float(row.length_m), min_len),
                    "roughness": conn_n,
                    "diameter_m": max(conn_diam * float(np.sqrt(max(global_cap_mult, 1e-4))), min_diam),
                }
            )

    # 3. Determine junctions vs outfalls dynamically from active topology.
    # SWMM 5 ERROR 141 forbids an [OUTFALLS] node from having >1 incoming conduit.
    # For any outfall with in_degree > 1 (e.g., mapped-only dead-end confluence),
    # keep the real node as a [JUNCTIONS] node and attach a short virtual outlet
    # conduit (VOUT_L_<id>) to a virtual [OUTFALLS] (VOUT_<id>).
    burial_depth = float(params.get("burial_depth_m", swmm_cfg["default_burial_depth_m"]))
    invert_offset = float(params.get("invert_elevation_offset_m", 0.0))
    outlet_stage = float(params.get("outlet_condition_stage_m", 0.0))

    nodes_df = network.nodes.copy()
    # Guard nullable elev_m (§6.1): infer from conditioned DEM if null, else raise
    null_elev_mask = nodes_df["elev_m"].isna() | ~np.isfinite(nodes_df["elev_m"].astype(float))
    if null_elev_mask.any():
        if dem_path is None or not Path(dem_path).exists():
            bad_ids = nodes_df.loc[null_elev_mask, "node_id"].astype(str).tolist()
            raise ValueError(
                f"Nodes {bad_ids} have null/non-finite elev_m and no DEM raster was provided to infer them"
            )
        import rasterio

        with rasterio.open(dem_path) as dsrc:
            coords = [(float(g.x), float(g.y)) for g in nodes_df.loc[null_elev_mask, "geometry"]]
            sampled = [float(val[0]) for val in dsrc.sample(coords)]
        nodes_df.loc[null_elev_mask, "elev_m"] = sampled
        nodes_df.loc[null_elev_mask, "provenance_elev"] = "INFERRED"
        log.info("Inferred null elev_m for %d node(s) from %s (tagged INFERRED)", int(null_elev_mask.sum()), dem_path)
    virtual_outfalls: list[dict[str, Any]] = []
    active_types: list[str] = []
    for row in nodes_df.itertuples():
        nid = str(row.node_id)
        if outgoing_counts.get(nid, 0) == 0:
            if incoming_counts.get(nid, 0) > 1:
                active_types.append("junction")
                v_nid = f"VOUT_{nid}"
                v_lid = f"VOUT_L_{nid}"
                virtual_outfalls.append(
                    {
                        "v_node_id": v_nid,
                        "v_link_id": v_lid,
                        "parent_node_id": nid,
                        "surf_elev_m": float(row.elev_m) - 0.10,
                        "x": float(row.geometry.x) + 10.0,
                        "y": float(row.geometry.y),
                    }
                )
                conduit_rows.append(
                    {
                        "link_id": v_lid,
                        "from_node": nid,
                        "to_node": v_nid,
                        "length_m": 10.0,
                        "roughness": 0.013,
                        "diameter_m": max(base_diam * 1.5, min_diam),
                    }
                )
            else:
                active_types.append("outfall")
        else:
            active_types.append("junction")
    nodes_df["active_node_type"] = active_types

    # 4. Build subcatchments
    eff_params = dict(params)
    eff_params["imperviousness"] = float(np.clip(params.get("imperviousness", 0.65) * imperv_scale, 0.01, 0.99))
    eff_params["infiltration_green_ampt_conductivity_mm_per_hr"] = max(
        float(params.get("infiltration_green_ampt_conductivity_mm_per_hr", 5.0)) * infil_scale, 0.05
    )

    if dem_path is not None and Path(dem_path).exists():
        subcatchments: list[SubcatchmentSpec] = build_subcatchments_from_terrain(
            nodes_df,
            Path(dem_path),
            Path(mask_path) if mask_path is not None else None,
            eff_params,
            swmm_cfg["subcatchment"],
            expected_crs=expected_crs,
            raingage_id="G1",
            node_type_col="active_node_type",
        )
    else:
        catchment_area_m2 = float(network.catchment.geometry.area.sum())
        subcatchments = build_subcatchments_uniform_fallback(
            nodes_df,
            catchment_area_m2,
            eff_params,
            swmm_cfg["subcatchment"],
            raingage_id="G1",
            node_type_col="active_node_type",
        )

    # 5. Format rainfall time series and simulation dates (UTC)
    ts_text, interval_min = format_swmm_timeseries(
        rainfall_df, series_name="TS_RAIN", rainfall_scale=rainfall_scale
    )
    ts_utc = pd.to_datetime(rainfall_df["timestamp_utc"], utc=True)
    start_utc: datetime = ts_utc.min().to_pydatetime().astimezone(timezone.utc)
    end_utc: datetime = (
        ts_utc.max().to_pydatetime().astimezone(timezone.utc)
        + timedelta(minutes=interval_min + int(swmm_cfg.get("end_time_pad_min", 60)))
    )

    connector_mode = (
        "with_all_connectors"
        if len(sorted_active_conns) == len(all_conn_ids) and len(all_conn_ids) > 0
        else ("partial_connectors" if sorted_active_conns else "mapped_only")
    )

    # 6. Render deterministic SWMM 5 .inp text
    lines: list[str] = [
        "[TITLE]",
        f";; FloodTwin-AI generated SWMM model (DO NOT HAND-EDIT)",
        f";; scenario_id={spec.scenario_id} exp_class={spec.exp_class} catchment={spec.catchment_id}",
        f";; event_id={spec.event_id} network_version={spec.network_version} connector_mode={connector_mode}",
        "",
        "[OPTIONS]",
        f"FLOW_UNITS           {swmm_cfg['flow_units']}",
        f"INFILTRATION         {swmm_cfg['infiltration_model']}",
        f"FLOW_ROUTING         {swmm_cfg['flow_routing']}",
        f"LINK_OFFSETS         {swmm_cfg['link_offsets']}",
        f"MIN_SLOPE            0",
        f"ALLOW_PONDING        {swmm_cfg['allow_ponding']}",
        f"SKIP_STEADY_STATE    NO",
        f"START_DATE           {start_utc.strftime('%m/%d/%Y')}",
        f"START_TIME           {start_utc.strftime('%H:%M:%S')}",
        f"REPORT_START_DATE    {start_utc.strftime('%m/%d/%Y')}",
        f"REPORT_START_TIME    {start_utc.strftime('%H:%M:%S')}",
        f"END_DATE             {end_utc.strftime('%m/%d/%Y')}",
        f"END_TIME             {end_utc.strftime('%H:%M:%S')}",
        f"DRY_DAYS             0",
        f"REPORT_STEP          {swmm_cfg['report_step']}",
        f"WET_STEP             {swmm_cfg['wet_step']}",
        f"DRY_STEP             {swmm_cfg['dry_step']}",
        f"ROUTING_STEP         0:00:{int(swmm_cfg['routing_step_sec']):02d}",
        "INERTIAL_DAMPING     PARTIAL",
        "NORMAL_FLOW_LIMITED  BOTH",
        "FORCE_MAIN_EQUATION  H-W",
        "VARIABLE_STEP        0.75",
        "LENGTHENING_STEP     0",
        "MIN_SURFAREA         1.167",
        "MAX_TRIALS           8",
        "HEAD_TOLERANCE       0.0015",
        "",
        "[EVAPORATION]",
        "CONSTANT             0.0",
        "DRY_ONLY             NO",
        "",
        "[RAINGAGES]",
        ";;Name           Format    Interval SCF      Source",
        f"G1               VOLUME    {_format_interval_hhmm(interval_min):<8s} 1.0      TIMESERIES TS_RAIN",
        "",
        "[SUBCATCHMENTS]",
        ";;Name           RainGage         Outlet           Area     %Imperv  Width    %Slope   CurbLen",
    ]
    for sc in subcatchments:
        lines.append(
            f"{sc.subcatchment_id:<16s} {sc.raingage_id:<16s} {sc.outlet_node_id:<16s} "
            f"{sc.area_ha:<8.4f} {sc.pct_imperv:<8.2f} {sc.width_m:<8.2f} {sc.slope_pct:<8.3f} 0"
        )

    lines.extend(
        [
            "",
            "[SUBAREAS]",
            ";;Subcatchment   N-Imperv   N-Perv     S-Imperv   S-Perv     PctZero    RouteTo",
        ]
    )
    for sc in subcatchments:
        lines.append(
            f"{sc.subcatchment_id:<16s} {sc.n_imperv:<10.4f} {sc.n_perv:<10.4f} "
            f"{sc.dstore_imperv_mm:<10.2f} {sc.dstore_perv_mm:<10.2f} {sc.pct_zero_imperv:<10.1f} OUTLET"
        )

    lines.extend(
        [
            "",
            "[INFILTRATION]",
            ";;Subcatchment   Suction    Ksat       IMD",
        ]
    )
    for sc in subcatchments:
        lines.append(
            f"{sc.subcatchment_id:<16s} {sc.suction_mm:<10.3f} {sc.ksat_mm_hr:<10.4f} {sc.init_deficit:<10.4f}"
        )

    lines.extend(
        [
            "",
            "[JUNCTIONS]",
            ";;Name           Elevation  MaxDepth   InitDepth  SurDepth   Aponded",
        ]
    )
    outfall_lines: list[str] = [
        "",
        "[OUTFALLS]",
        ";;Name           Elevation  Type       StageData        Gated",
    ]
    coord_lines: list[str] = [
        "",
        "[COORDINATES]",
        ";;Node           X-Coord            Y-Coord",
    ]

    # Per Role C's c003_morris review (reports/c_ranges_review.md #1), a uniform global
    # invert shift shifts every invert, rim, and outfall stage identically (zero hydraulic
    # effect). When invert_elevation_offset_m != 0.0, apply a seeded per-node perturbation
    # in [-|offset|, +|offset|] so relative conduit slopes vary across scenarios while
    # midpoint (0.0) runs remain unperturbed and bit-for-bit deterministic.
    inv_amp = abs(float(invert_offset))
    inv_rng = make_rng(spec.seed) if inv_amp > 0.0 else None

    for row in nodes_df.itertuples():
        nid = str(row.node_id)
        surf_elev = float(row.elev_m)
        node_offset = float(inv_rng.uniform(-inv_amp, inv_amp)) if inv_rng is not None else 0.0
        invert_m = surf_elev - burial_depth + node_offset
        coord_lines.append(f"{nid:<16s} {row.geometry.x:<18.3f} {row.geometry.y:<18.3f}")
        if row.active_node_type == "outfall":
            if outlet_stage > 0.0:
                stage_m = invert_m + outlet_stage
                outfall_lines.append(f"{nid:<16s} {invert_m:<10.3f} FIXED      {stage_m:<16.3f} NO")
            else:
                outfall_lines.append(f"{nid:<16s} {invert_m:<10.3f} FREE                        NO")
        else:
            lines.append(f"{nid:<16s} {invert_m:<10.3f} {burial_depth:<10.3f} 0          0          0")

    for vo in virtual_outfalls:
        v_inv = vo["surf_elev_m"] - burial_depth
        coord_lines.append(f"{vo['v_node_id']:<16s} {vo['x']:<18.3f} {vo['y']:<18.3f}")
        if outlet_stage > 0.0:
            outfall_lines.append(
                f"{vo['v_node_id']:<16s} {v_inv:<10.3f} FIXED      {v_inv + outlet_stage:<16.3f} NO"
            )
        else:
            outfall_lines.append(f"{vo['v_node_id']:<16s} {v_inv:<10.3f} FREE                        NO")

    lines.extend(outfall_lines)

    lines.extend(
        [
            "",
            "[CONDUITS]",
            ";;Name           FromNode         ToNode           Length     Roughness  InOffset   OutOffset  InitFlow   MaxFlow",
        ]
    )
    xsec_lines: list[str] = [
        "",
        "[XSECTIONS]",
        ";;Link           Shape        Geom1            Geom2      Geom3      Geom4      Barrels",
    ]
    for c in conduit_rows:
        lines.append(
            f"{c['link_id']:<16s} {c['from_node']:<16s} {c['to_node']:<16s} "
            f"{c['length_m']:<10.2f} {c['roughness']:<10.5f} 0          0          0          0"
        )
        xsec_lines.append(
            f"{c['link_id']:<16s} CIRCULAR     {c['diameter_m']:<16.4f} 0          0          0          1"
        )

    lines.extend(xsec_lines)
    lines.extend(["", "[TIMESERIES]", ts_text])
    lines.extend(
        [
            "",
            "[REPORT]",
            "INPUT      NO",
            "CONTROLS   NO",
            "SUBCATCHMENTS ALL",
            "NODES ALL",
            "LINKS ALL",
        ]
    )
    lines.extend(coord_lines)
    lines.append("")

    inp_text = "\n".join(lines)
    inp_hash = sha256_bytes(inp_text.encode("utf-8"))

    return BuiltModel(
        inp_text=inp_text,
        inp_hash=inp_hash,
        connector_mode=connector_mode,
        active_connector_ids=tuple(sorted_active_conns),
        node_ids=tuple(str(nid) for nid in nodes_df["node_id"]),
        link_ids=tuple(str(c["link_id"]) for c in conduit_rows),
        virtual_outfall_nodes=tuple(vo["v_node_id"] for vo in virtual_outfalls),
        subcatchment_count=len(subcatchments),
        total_catchment_area_ha=round(sum(sc.area_ha for sc in subcatchments), 4),
    )
