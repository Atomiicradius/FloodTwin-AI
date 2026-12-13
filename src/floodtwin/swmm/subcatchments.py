"""Subcatchment delineation and runoff parameter assignment from Role A's terrain products.

Reads Role A's ``nodes`` layer (EPSG:32643) and clipped terrain rasters
(``dem_conditioned.tif``, ``catchment_mask.tif``, EPSG:32643) to assign each
catchment pixel to its nearest junction node, computing area (ha), mean
terrain slope (%), and characteristic flow width (m).

Assumptions (documented explicitly per P2):
- Subcatchment partitioning uses nearest-junction (Voronoi) assignment inside
  the DEM-derived catchment mask. This is an MVP terrain-scale approximation
  because storm-drain inlet locations are not mapped in public KMLs.
- Imperviousness and Green-Ampt infiltration parameters come from
  ``configs/params/ranges.yaml`` (no surveyed soil/imperviousness layer).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio
from scipy.spatial import cKDTree

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SubcatchmentSpec:
    """SWMM subcatchment record (SI units, EPSG:32643)."""

    subcatchment_id: str
    outlet_node_id: str
    raingage_id: str
    area_ha: float
    pct_imperv: float
    width_m: float
    slope_pct: float
    suction_mm: float
    ksat_mm_hr: float
    init_deficit: float
    n_imperv: float
    n_perv: float
    dstore_imperv_mm: float
    dstore_perv_mm: float
    pct_zero_imperv: float


def build_subcatchments_from_terrain(
    nodes: gpd.GeoDataFrame,
    dem_path: Path,
    mask_path: Path | None,
    params: dict[str, float],
    sub_cfg: dict[str, Any],
    *,
    expected_crs: str = "EPSG:32643",
    raingage_id: str = "G1",
    node_type_col: str = "node_type",
) -> list[SubcatchmentSpec]:
    """Partition catchment terrain into SWMM subcatchments draining to junction nodes.

    Args:
        nodes: Role A ``nodes`` GeoDataFrame in ``expected_crs`` (EPSG:32643).
        dem_path: Path to Role A's conditioned DEM GeoTIFF (EPSG:32643, metres).
        mask_path: Optional path to ``catchment_mask.tif`` (1 inside basin, 0 outside).
        params: Sampled parameter dictionary (SI units, from ``ranges.yaml`` / ``ScenarioSpec``).
        sub_cfg: ``swmm.subcatchment`` dict from ``configs/swmm.yaml``.
        expected_crs: Required metric CRS (default ``EPSG:32643``).
        raingage_id: SWMM rain gage name.
        node_type_col: ``"node_type"`` (mapped-only) or ``"node_type_if_connected"``.

    Returns:
        Deterministic list of ``SubcatchmentSpec`` sorted by ``subcatchment_id``.

    Raises:
        ValueError: If CRS mismatches ``expected_crs`` or no valid cells exist.
    """
    if nodes.crs is None or nodes.crs.to_string() != expected_crs:
        raise ValueError(f"nodes CRS must be {expected_crs}, got {nodes.crs}")

    with rasterio.open(dem_path) as src:
        if src.crs is None or src.crs.to_string() != expected_crs:
            raise ValueError(f"DEM CRS must be {expected_crs}, got {src.crs}")
        dem = src.read(1).astype(np.float64)
        nodata = src.nodata
        transform = src.transform
        cell_w = abs(float(transform.a))
        cell_h = abs(float(transform.e))
        cell_area_m2 = cell_w * cell_h

    valid = np.isfinite(dem)
    if nodata is not None:
        valid &= dem != nodata

    if mask_path is not None and Path(mask_path).exists():
        with rasterio.open(mask_path) as msrc:
            if msrc.crs is None or msrc.crs.to_string() != expected_crs:
                raise ValueError(f"Mask CRS must be {expected_crs}, got {msrc.crs}")
            mask_arr = msrc.read(1)
            if mask_arr.shape != dem.shape:
                raise ValueError(
                    f"catchment_mask shape {mask_arr.shape} does not match DEM shape {dem.shape}"
                )
            valid &= mask_arr > 0

    rows, cols = np.nonzero(valid)
    if len(rows) == 0:
        raise ValueError(f"No valid catchment cells found in {dem_path}")

    # Compute local terrain slope (%) via central differences on conditioned DEM
    dem_filled = np.where(valid, dem, np.nanmedian(dem[valid]))
    dz_dy, dz_dx = np.gradient(dem_filled, cell_h, cell_w)
    slope_pct_grid = np.hypot(dz_dx, dz_dy) * 100.0
    slope_pct_grid = np.clip(
        slope_pct_grid,
        float(sub_cfg["min_slope_pct"]),
        float(sub_cfg["max_slope_pct"]),
    )

    # Prefer junction nodes as subcatchment outlets; fall back to all nodes if none
    junc_mask = nodes[node_type_col] != "outfall"
    target_nodes = nodes[junc_mask] if junc_mask.any() else nodes
    target_nodes = target_nodes.sort_values("node_id").reset_index(drop=True)

    node_xy = np.column_stack([target_nodes.geometry.x.to_numpy(), target_nodes.geometry.y.to_numpy()])
    cell_x = transform.c + (cols + 0.5) * transform.a
    cell_y = transform.f + (rows + 0.5) * transform.e
    cell_xy = np.column_stack([cell_x, cell_y])

    tree = cKDTree(node_xy)
    _, nearest_idx = tree.query(cell_xy, k=1)

    imperv_frac = float(np.clip(params.get("imperviousness", 0.65), 0.0, 1.0))
    suction_mm = float(params.get("infiltration_green_ampt_suction_mm", 150.0))
    ksat_mm_hr = float(params.get("infiltration_green_ampt_conductivity_mm_per_hr", 5.0))
    init_deficit = float(params.get("infiltration_green_ampt_initial_deficit", 0.20))
    width_factor = float(sub_cfg.get("width_factor", 1.0))
    min_area_ha = float(sub_cfg.get("min_area_ha", 0.5))

    specs: list[SubcatchmentSpec] = []
    cell_slopes = slope_pct_grid[rows, cols]
    for idx, node_row in enumerate(target_nodes.itertuples()):
        sel = nearest_idx == idx
        count = int(np.sum(sel))
        if count == 0:
            continue
        area_m2 = count * cell_area_m2
        area_ha = max(area_m2 / 10_000.0, min_area_ha)
        mean_slope = float(np.mean(cell_slopes[sel]))
        width_m = max(width_factor * float(np.sqrt(area_ha * 10_000.0)), 10.0)
        specs.append(
            SubcatchmentSpec(
                subcatchment_id=f"SC_{node_row.node_id}",
                outlet_node_id=str(node_row.node_id),
                raingage_id=raingage_id,
                area_ha=round(area_ha, 4),
                pct_imperv=round(imperv_frac * 100.0, 2),
                width_m=round(width_m, 2),
                slope_pct=round(mean_slope, 3),
                suction_mm=round(suction_mm, 3),
                ksat_mm_hr=round(ksat_mm_hr, 4),
                init_deficit=round(init_deficit, 4),
                n_imperv=float(sub_cfg["n_imperv"]),
                n_perv=float(sub_cfg["n_perv"]),
                dstore_imperv_mm=float(sub_cfg["dstore_imperv_mm"]),
                dstore_perv_mm=float(sub_cfg["dstore_perv_mm"]),
                pct_zero_imperv=float(sub_cfg["pct_zero_imperv"]),
            )
        )
    return specs


def build_subcatchments_uniform_fallback(
    nodes: gpd.GeoDataFrame,
    catchment_area_m2: float,
    params: dict[str, float],
    sub_cfg: dict[str, Any],
    *,
    raingage_id: str = "G1",
    node_type_col: str = "node_type",
) -> list[SubcatchmentSpec]:
    """Create uniform-area subcatchments for unit-test / toy networks without a DEM raster."""
    junc_mask = nodes[node_type_col] != "outfall"
    target_nodes = nodes[junc_mask] if junc_mask.any() else nodes
    target_nodes = target_nodes.sort_values("node_id").reset_index(drop=True)
    n_junc = max(len(target_nodes), 1)
    area_ha = max((catchment_area_m2 / n_junc) / 10_000.0, float(sub_cfg.get("min_area_ha", 0.5)))
    width_m = max(float(sub_cfg.get("width_factor", 1.0)) * float(np.sqrt(area_ha * 10_000.0)), 10.0)
    imperv_frac = float(np.clip(params.get("imperviousness", 0.65), 0.0, 1.0))

    specs: list[SubcatchmentSpec] = []
    for node_row in target_nodes.itertuples():
        specs.append(
            SubcatchmentSpec(
                subcatchment_id=f"SC_{node_row.node_id}",
                outlet_node_id=str(node_row.node_id),
                raingage_id=raingage_id,
                area_ha=round(area_ha, 4),
                pct_imperv=round(imperv_frac * 100.0, 2),
                width_m=round(width_m, 2),
                slope_pct=round(float(sub_cfg.get("min_slope_pct", 0.5)) * 2.0, 3),
                suction_mm=round(float(params.get("infiltration_green_ampt_suction_mm", 150.0)), 3),
                ksat_mm_hr=round(float(params.get("infiltration_green_ampt_conductivity_mm_per_hr", 5.0)), 4),
                init_deficit=round(float(params.get("infiltration_green_ampt_initial_deficit", 0.20)), 4),
                n_imperv=float(sub_cfg["n_imperv"]),
                n_perv=float(sub_cfg["n_perv"]),
                dstore_imperv_mm=float(sub_cfg["dstore_imperv_mm"]),
                dstore_perv_mm=float(sub_cfg["dstore_perv_mm"]),
                pct_zero_imperv=float(sub_cfg["pct_zero_imperv"]),
            )
        )
    return specs
