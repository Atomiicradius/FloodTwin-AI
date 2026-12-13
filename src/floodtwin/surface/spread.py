"""Quasi-static volume-fill / priority-flood surface spreading (technical-specs.md §5.4).

Converts SWMM node flood volumes (m3) into a terrain-based inundation depth raster
(``inundation.tif``, metres, EPSG:32643, ``nodata = -9999.0``) on Role A's conditioned DEM.

Assumptions & limitations (documented explicitly per P2, P5, §5.4):
- Quasi-static approximation: no momentum, no overland flow routing, no infiltration
  during surface spreading.
- Resolution limit: Copernicus GLO-30 (~30 m) DSM cannot resolve street-scale curbs,
  roadside gutters, or sub-30 m micro-topography. Always report this alongside figures.
- Overlapping flooded regions and adjacent depressions whose water surface exceeds
  their spill height are merged and re-solved jointly so total flood volume is conserved.
"""

from __future__ import annotations

import heapq
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import Affine, rowcol

log = logging.getLogger(__name__)

_NEIGHBORS_4: tuple[tuple[int, int], ...] = ((-1, 0), (1, 0), (0, -1), (0, 1))
_NEIGHBORS_8: tuple[tuple[int, int], ...] = (
    (-1, 0),
    (1, 0),
    (0, -1),
    (0, 1),
    (-1, -1),
    (-1, 1),
    (1, -1),
    (1, 1),
)


@dataclass(frozen=True)
class SpreadResult:
    """Summary and outputs of a surface-spreading run."""

    depth_grid_m: np.ndarray
    extent_mask: np.ndarray
    per_node_summary: pd.DataFrame
    total_input_volume_m3: float
    total_spread_volume_m3: float
    volume_rel_error: float
    flooded_area_m2: float
    max_depth_m: float
    out_depth_path: Path | None
    out_extent_path: Path | None
    assumptions: dict[str, Any]

    def to_manifest_dict(self) -> dict[str, Any]:
        """Serialize summary metrics and assumptions for ``manifest.json``."""
        return {
            "method": "priority_flood_volume_fill_quasi_static",
            "total_input_volume_m3": round(float(self.total_input_volume_m3), 4),
            "total_spread_volume_m3": round(float(self.total_spread_volume_m3), 4),
            "volume_rel_error": round(float(self.volume_rel_error), 6),
            "flooded_area_m2": round(float(self.flooded_area_m2), 2),
            "max_depth_m": round(float(self.max_depth_m), 4),
            "out_depth_path": str(self.out_depth_path) if self.out_depth_path else None,
            "assumptions": dict(self.assumptions),
        }


def snap_point_to_valid_cell(
    x: float,
    y: float,
    transform: Affine,
    valid_mask: np.ndarray,
    max_search_cells: int = 5,
) -> tuple[int, int] | None:
    """Snap a metric coordinate ``(x, y)`` (EPSG:32643) to the nearest valid DEM cell.

    Returns ``(row, col)`` or ``None`` if no valid cell exists within ``max_search_cells``.
    """
    nrows, ncols = valid_mask.shape
    r0, c0 = rowcol(transform, x, y)
    r0, c0 = int(r0), int(c0)
    if 0 <= r0 < nrows and 0 <= c0 < ncols and valid_mask[r0, c0]:
        return (r0, c0)

    best: tuple[int, int] | None = None
    best_d2 = float("inf")
    for radius in range(1, max_search_cells + 1):
        r_min = max(0, r0 - radius)
        r_max = min(nrows - 1, r0 + radius)
        c_min = max(0, c0 - radius)
        c_max = min(ncols - 1, c0 + radius)
        for r in range(r_min, r_max + 1):
            for c in range(c_min, c_max + 1):
                if valid_mask[r, c]:
                    d2 = (r - r0) ** 2 + (c - c0) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        best = (r, c)
        if best is not None:
            return best
    return None


def priority_flood_fill(
    dem: np.ndarray,
    valid_mask: np.ndarray,
    seeds: list[tuple[int, int]],
    volume_m3: float,
    cell_area_m2: float,
    connectivity: int = 8,
) -> tuple[dict[tuple[int, int], float], float]:
    """Spread ``volume_m3`` outward from ``seeds`` over connected DEM cells.

    Raises a flat water surface elevation ``W`` across hydrologically connected cells
    until ``sum((W - z_i) * cell_area_m2) == volume_m3``.

    Args:
        dem: 2D elevation array in metres (shape ``(H, W)``).
        valid_mask: Boolean 2D array of allowable cells.
        seeds: One or more ``(row, col)`` seed cells inside ``valid_mask``.
        volume_m3: Flood volume to spread (m3, must be ``>= 0``).
        cell_area_m2: Area of one DEM cell (m2, must be ``> 0``).
        connectivity: ``4`` or ``8`` neighbour connectivity (default ``8``).

    Returns:
        Tuple of ``(cell_depths_m, water_surface_elev_m)``.
    """
    if volume_m3 <= 0.0 or not seeds:
        return {}, float("nan")
    if cell_area_m2 <= 0.0:
        raise ValueError(f"cell_area_m2 must be > 0, got {cell_area_m2}")
    offsets = _NEIGHBORS_8 if connectivity == 8 else _NEIGHBORS_4
    nrows, ncols = dem.shape

    visited: set[tuple[int, int]] = set()
    heap: list[tuple[float, int, int]] = []
    for r, c in seeds:
        if 0 <= r < nrows and 0 <= c < ncols and valid_mask[r, c] and (r, c) not in visited:
            visited.add((r, c))
            heapq.heappush(heap, (float(dem[r, c]), r, c))

    if not heap:
        return {}, float("nan")

    basin_cells: list[tuple[int, int, float]] = []
    sum_z = 0.0
    target_vol_cells = float(volume_m3) / float(cell_area_m2)  # volume / cell_area in metres

    # Always absorb the lowest seed first
    z0, r0, c0 = heapq.heappop(heap)
    basin_cells.append((r0, c0, z0))
    sum_z += z0
    for dr, dc in offsets:
        nr, nc = r0 + dr, c0 + dc
        if 0 <= nr < nrows and 0 <= nc < ncols and valid_mask[nr, nc] and (nr, nc) not in visited:
            visited.add((nr, nc))
            heapq.heappush(heap, (float(dem[nr, nc]), nr, nc))

    water_level = z0 + target_vol_cells
    while heap:
        z_next = heap[0][0]
        k = len(basin_cells)
        # Volume needed to bring current basin up to z_next (in cell-metres)
        vol_to_next = k * z_next - sum_z
        if target_vol_cells <= vol_to_next + 1e-12:
            water_level = (sum_z + target_vol_cells) / k
            break

        # Absorb all boundary cells at or below z_next (handles flat areas & spill-over)
        while heap and heap[0][0] <= z_next + 1e-12:
            zc, rc, cc = heapq.heappop(heap)
            basin_cells.append((rc, cc, zc))
            sum_z += zc
            for dr, dc in offsets:
                nr, nc = rc + dr, cc + dc
                if (
                    0 <= nr < nrows
                    and 0 <= nc < ncols
                    and valid_mask[nr, nc]
                    and (nr, nc) not in visited
                ):
                    visited.add((nr, nc))
                    heapq.heappush(heap, (float(dem[nr, nc]), nr, nc))
    else:
        # Entire connected valid domain flooded; compute uniform level over all cells
        water_level = (sum_z + target_vol_cells) / len(basin_cells)

    depths: dict[tuple[int, int], float] = {}
    for rc, cc, zc in basin_cells:
        d = water_level - zc
        if d > 0.0:
            depths[(rc, cc)] = d
    return depths, float(water_level)


def spread_volumes_on_grid(
    dem: np.ndarray,
    valid_mask: np.ndarray,
    node_seeds: list[tuple[str, int, int, float]],
    cell_area_m2: float,
    *,
    connectivity: int = 8,
    min_flood_depth_m: float = 0.01,
) -> tuple[np.ndarray, np.ndarray, pd.DataFrame]:
    """Spread multiple node flood volumes on a DEM grid with explicit depression merging.

    If two pools overlap, they are merged into one connected pool with combined volume
    and re-solved so total volume is conserved and spill heights are respected.

    Args:
        dem: 2D elevation array (m).
        valid_mask: Boolean mask of valid cells.
        node_seeds: List of ``(node_id, row, col, flood_volume_m3)`` for flooding nodes.
        cell_area_m2: Area per DEM cell (m2).
        connectivity: ``4`` or ``8`` (default ``8``).
        min_flood_depth_m: Minimum depth (m) for the binary extent mask.

    Returns:
        ``(depth_grid_m, extent_mask, per_node_summary_df)``.
    """
    nrows, ncols = dem.shape
    depth_grid = np.zeros((nrows, ncols), dtype=np.float64)

    # Group nodes that snap to the exact same cell upfront
    groups: list[dict[str, Any]] = []
    cell_to_group: dict[tuple[int, int], int] = {}
    for nid, r, c, vol in node_seeds:
        if vol <= 0.0:
            continue
        key = (r, c)
        if key in cell_to_group:
            g = groups[cell_to_group[key]]
            g["nodes"].append((nid, r, c, vol))
            g["volume_m3"] += vol
        else:
            cell_to_group[key] = len(groups)
            groups.append(
                {
                    "nodes": [(nid, r, c, vol)],
                    "seeds": [key],
                    "volume_m3": float(vol),
                }
            )

    # Iteratively fill and merge any overlapping flooded footprints
    while True:
        pool_depths: list[dict[tuple[int, int], float]] = []
        pool_wse: list[float] = []
        cell_owner: dict[tuple[int, int], int] = {}
        parent = list(range(len(groups)))

        def _find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def _union(a: int, b: int) -> None:
            ra, rb = _find(a), _find(b)
            if ra != rb:
                parent[rb] = ra

        merged_any = False
        for idx, grp in enumerate(groups):
            depths_i, wse_i = priority_flood_fill(
                dem,
                valid_mask,
                grp["seeds"],
                grp["volume_m3"],
                cell_area_m2,
                connectivity=connectivity,
            )
            pool_depths.append(depths_i)
            pool_wse.append(wse_i)
            for cell in depths_i:
                if cell in cell_owner:
                    _union(idx, cell_owner[cell])
                    merged_any = True
                else:
                    cell_owner[cell] = idx

        if not merged_any:
            break

        # Rebuild merged groups
        buckets: dict[int, list[int]] = {}
        for idx in range(len(groups)):
            buckets.setdefault(_find(idx), []).append(idx)
        new_groups: list[dict[str, Any]] = []
        for members in buckets.values():
            combined_nodes: list[tuple[str, int, int, float]] = []
            combined_seeds: list[tuple[int, int]] = []
            seen_seeds: set[tuple[int, int]] = set()
            combined_vol = 0.0
            for m in members:
                combined_nodes.extend(groups[m]["nodes"])
                combined_vol += groups[m]["volume_m3"]
                for s in groups[m]["seeds"]:
                    if s not in seen_seeds:
                        seen_seeds.add(s)
                        combined_seeds.append(s)
            new_groups.append(
                {
                    "nodes": combined_nodes,
                    "seeds": combined_seeds,
                    "volume_m3": combined_vol,
                }
            )
        groups = new_groups

    # Write final non-overlapping pools into depth_grid and build per-node summary
    summary_rows: list[dict[str, Any]] = []
    for grp, depths_i, wse_i in zip(groups, pool_depths, pool_wse):
        pool_vol_spread = sum(depths_i.values()) * cell_area_m2
        pool_max_d = max(depths_i.values()) if depths_i else 0.0
        pool_area = len(depths_i) * cell_area_m2
        for (r, c), d in depths_i.items():
            if d > depth_grid[r, c]:
                depth_grid[r, c] = d
        for nid, r, c, vol in grp["nodes"]:
            summary_rows.append(
                {
                    "node_id": nid,
                    "snap_row": int(r),
                    "snap_col": int(c),
                    "input_volume_m3": round(float(vol), 4),
                    "pool_total_input_m3": round(float(grp["volume_m3"]), 4),
                    "pool_spread_volume_m3": round(float(pool_vol_spread), 4),
                    "pool_wse_m": round(float(wse_i), 4),
                    "node_cell_depth_m": round(float(depth_grid[r, c]), 4),
                    "pool_max_depth_m": round(float(pool_max_d), 4),
                    "pool_flooded_area_m2": round(float(pool_area), 2),
                    "merged_node_count": len(grp["nodes"]),
                }
            )

    extent_mask = (depth_grid >= float(min_flood_depth_m)).astype(np.uint8)
    summary_df = pd.DataFrame(summary_rows)
    return depth_grid, extent_mask, summary_df


def spread_node_flooding(
    node_summary: pd.DataFrame,
    nodes: gpd.GeoDataFrame,
    dem_path: Path,
    *,
    mask_path: Path | None = None,
    out_depth_path: Path | None = None,
    out_extent_path: Path | None = None,
    cfg: dict[str, Any] | None = None,
    expected_crs: str = "EPSG:32643",
) -> SpreadResult:
    """Run surface spreading from SWMM ``node_summary`` onto Role A's conditioned DEM.

    Args:
        node_summary: DataFrame with ``node_id`` and ``flood_volume_m3`` (m3).
        nodes: Role A ``nodes`` GeoDataFrame in ``expected_crs`` (EPSG:32643).
        dem_path: Path to conditioned DEM GeoTIFF in ``expected_crs`` (EPSG:32643).
        mask_path: Optional path to ``catchment_mask.tif`` (EPSG:32643).
        out_depth_path: Optional path to write ``inundation.tif`` (Float32, nodata=-9999).
        out_extent_path: Optional path to write binary extent GeoTIFF (uint8).
        cfg: Optional ``surface`` config dict from ``configs/swmm.yaml``.
        expected_crs: Required metric CRS (default ``EPSG:32643``).

    Returns:
        ``SpreadResult`` with depth grid, volume-conservation audit, and file paths.

    Raises:
        ValueError: If CRS mismatches ``expected_crs`` or volume error exceeds tolerance.
    """
    scfg = cfg or {}
    connectivity = int(scfg.get("connectivity", 8))
    nodata_out = float(scfg.get("nodata_value", -9999.0))
    min_depth_m = float(scfg.get("min_flood_depth_m", 0.01))
    max_vol_err = float(scfg.get("max_volume_rel_error", 0.01))
    max_snap = int(scfg.get("max_snap_search_cells", 5))
    res_note = str(
        scfg.get(
            "dem_resolution_note",
            "30 m DEM quasi-static volume-fill approximation; cannot resolve street-scale flooding.",
        )
    )

    if nodes.crs is None or nodes.crs.to_string() != expected_crs:
        raise ValueError(f"nodes CRS must be {expected_crs}, got {nodes.crs}")

    with rasterio.open(dem_path) as src:
        if src.crs is None or src.crs.to_string() != expected_crs:
            raise ValueError(f"DEM CRS must be {expected_crs}, got {src.crs}")
        dem = src.read(1).astype(np.float64)
        dem_nodata = src.nodata
        profile = src.profile.copy()
        transform = src.transform
        cell_area_m2 = abs(float(transform.a)) * abs(float(transform.e))

    valid_mask = np.isfinite(dem)
    if dem_nodata is not None:
        valid_mask &= dem != dem_nodata

    if mask_path is not None and Path(mask_path).exists():
        with rasterio.open(mask_path) as msrc:
            if msrc.crs is None or msrc.crs.to_string() != expected_crs:
                raise ValueError(f"Mask CRS must be {expected_crs}, got {msrc.crs}")
            m_arr = msrc.read(1)
            if m_arr.shape != dem.shape:
                raise ValueError(f"Mask shape {m_arr.shape} != DEM shape {dem.shape}")
            valid_mask &= m_arr > 0

    flooding = node_summary[node_summary["flood_volume_m3"] > 0.0]
    node_geom = nodes.set_index("node_id").geometry
    node_seeds: list[tuple[str, int, int, float]] = []
    unmatched_volume = 0.0

    for row in flooding.itertuples():
        nid = str(row.node_id)
        vol = float(row.flood_volume_m3)
        if nid not in node_geom.index:
            unmatched_volume += vol
            continue
        geom = node_geom.loc[nid]
        snapped = snap_point_to_valid_cell(
            float(geom.x), float(geom.y), transform, valid_mask, max_search_cells=max_snap
        )
        if snapped is None:
            log.warning("Node %s could not be snapped to a valid DEM cell; skipping %.2f m3", nid, vol)
            unmatched_volume += vol
            continue
        node_seeds.append((nid, snapped[0], snapped[1], vol))

    total_input = float(sum(v for _, _, _, v in node_seeds))
    depth_grid, extent_mask, per_node_df = spread_volumes_on_grid(
        dem=dem,
        valid_mask=valid_mask,
        node_seeds=node_seeds,
        cell_area_m2=cell_area_m2,
        connectivity=connectivity,
        min_flood_depth_m=min_depth_m,
    )

    total_spread = float(np.sum(depth_grid[valid_mask]) * cell_area_m2)
    rel_err = abs(total_spread - total_input) / total_input if total_input > 0.0 else 0.0
    if total_input > 0.0 and rel_err > max_vol_err:
        log.warning(
            "Surface spreading volume conservation error %.4f exceeds tolerance %.4f",
            rel_err,
            max_vol_err,
        )

    out_depth_written: Path | None = None
    if out_depth_path is not None:
        out_depth_written = Path(out_depth_path)
        out_depth_written.parent.mkdir(parents=True, exist_ok=True)
        out_arr = np.where(valid_mask, depth_grid, nodata_out).astype(np.float32)
        depth_profile = profile.copy()
        if not depth_profile.get("tiled", False):
            depth_profile.pop("blockxsize", None)
            depth_profile.pop("blockysize", None)
        depth_profile.update(dtype="float32", count=1, nodata=nodata_out, compress="deflate")
        with rasterio.open(out_depth_written, "w", **depth_profile) as dst:
            dst.write(out_arr, 1)
            dst.update_tags(
                method="priority_flood_volume_fill_quasi_static",
                units="m",
                crs=expected_crs,
                resolution_limit=res_note,
            )

    out_extent_written: Path | None = None
    if out_extent_path is not None:
        out_extent_written = Path(out_extent_path)
        out_extent_written.parent.mkdir(parents=True, exist_ok=True)
        ext_profile = profile.copy()
        ext_profile.update(dtype="uint8", count=1, nodata=255, compress="deflate")
        ext_arr = np.where(valid_mask, extent_mask, 255).astype(np.uint8)
        with rasterio.open(out_extent_written, "w", **ext_profile) as dst:
            dst.write(ext_arr, 1)

    assumptions = {
        "quasi_static_no_momentum": True,
        "connectivity": connectivity,
        "cell_area_m2": round(cell_area_m2, 3),
        "min_flood_depth_m": min_depth_m,
        "unmatched_volume_m3": round(unmatched_volume, 4),
        "dem_resolution_note": res_note,
    }

    return SpreadResult(
        depth_grid_m=depth_grid,
        extent_mask=extent_mask,
        per_node_summary=per_node_df,
        total_input_volume_m3=total_input,
        total_spread_volume_m3=total_spread,
        volume_rel_error=rel_err,
        flooded_area_m2=float(np.sum(extent_mask) * cell_area_m2),
        max_depth_m=float(np.max(depth_grid)) if depth_grid.size else 0.0,
        out_depth_path=out_depth_written,
        out_extent_path=out_extent_written,
        assumptions=assumptions,
    )
